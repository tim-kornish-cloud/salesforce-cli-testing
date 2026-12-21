"""
Author: Timothy Kornish
Created Date: December 18, 2026
Description:
             Step 1. Set up connection to mssql.
             Step 2. Query migrated accounts from sf org for deletion.
             Step 3. Add row that should fallout to test failure response
             Step 4. Use sf cli to upload csv data into sf org to delete accounts
             Step 5. Retrieve delete job results using job_id.
             Step 6. Upload both success and failure results to mssql db.
             Step 7. Choose which reporting tables to purge:
                     insert, update, and delete tables for accounts
"""

# used to interact with mssql db
import duckdb
# used to to process duckdb query results into csv
import pandas as pd
# used to upload csv records into sf through sf cli
import subprocess
# used to track timings of steps in script
import logging as log
import coloredlogs
# used to pull .env variables into script for login
import os
from dotenv import load_dotenv
# use json to parse stdout from cli operations
import json
#import sys to exit script when no records to delete found
import sys

def confirm_continue(prompt="Do you want to continue? (y/n): "):
    while True:
        choice = input(prompt).strip().lower()
        if choice in ("y", "yes"):
            log.info(f"[Entered: {choice}, continuing to purge of tables]")
            return True
        elif choice in ("n", "no"):
            log.info(f"[Entered: {choice}, will not purge tables]")
            return False
        else:
            log.info("Invalid input. Please enter 'y' or 'n'.")

#-------------------------------------------------------------------------------
# Step 1. Set up connection to mssql.
#-------------------------------------------------------------------------------

# initialize the console logging to aid in time estimate of execution scripts
coloredlogs.install()
# establish duck db connection
connection = duckdb.connect()
# Loads variables from .env into the environment
load_dotenv()
# set up env variables as script variables
mssql_server = os.getenv("MSSQL_SERVER")
mssql_database = os.getenv("MSSQL_RCA_DATABASE")
mssql_trusted_connection = os.getenv("MSSQL_TRUSTED_CONNECTION")
mssql_table = "SF_CPQ_STG_Accounts"

log.info(f"[Initialize duckdb connection with mssql db: {mssql_database}]")
# install mssql to duck db from community
# Ensure "FROM community" is explicitly included
connection.sql("FORCE INSTALL mssql FROM community; LOAD mssql;")
# attach mssql to duckdb
connection.sql(f"ATTACH 'Server={mssql_server};Database={mssql_database};Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes' AS mssql_db (TYPE mssql);")

#-------------------------------------------------------------------------------
# Step 2. Query migrated accounts from sf org for deletion.
#-------------------------------------------------------------------------------

# set up query of migrated records to export into csv from salesforce
query = "SELECT Id, Account_Number_External_ID__c FROM Account WHERE Migrated_Record__c = true"
# select to query records from
org = "RCA-testing"
# set up filename of where to store Ids for records to be deleted
output_file = "./CSV/OUTPUTS/migrated_accounts_to_delete.csv"

# create sf cli query command parameters
command = [
    "sf",
    "data",
    "query",
    "--query",
    f"{query}",
    "--target-org",
    f"{org}",
    "--result-format",
    "csv",
    "--output-file",
    f"{output_file}"
]

# Execute the command
log.info(f"[Query account records to delete from org: {org}]")
result = subprocess.run(
    command,
    capture_output=True,
    text=True,
    shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
)
log.info(f"[Completed query account records to delete from org: {org}]")

# Check if the command succeeded
if result.returncode == 0:
  log.info("[Command succeeded]")
else:
  log.exception(f"[Command failed: {result.stderr or result.stdout}]")

# read output from query into df
accounts_to_delete_df = pd.read_csv(output_file)

# if accounts to delete is empty exit script, nothing to delete
if accounts_to_delete_df.empty:
    log.info(f"[no accounts to delete found, exist script]")
    sys.exit()

#-------------------------------------------------------------------------------
# Step 3. Add row that should fallout to test failure response
#-------------------------------------------------------------------------------

log.info(f"[Add row to accounts df that will fail insert for testing.]")
# add another row that should fail on upload.
failing_row = pd.DataFrame([{"Id" : "failing account Id",
                             "Account_Number_External_ID__c" : "asdf"}])

accounts_to_delete_df = pd.concat([accounts_to_delete_df, failing_row], ignore_index=True)


# set new table name for accounts to delete
new_table_name = "plr_accounts_to_delete"

# report accounts to delete to mssql table if csv is not empty
if not accounts_to_delete_df.empty:
    log.info(f"[Upload accounts to delete to mssql table: {new_table_name}]")
    connection.execute(f"""
        CREATE OR REPLACE TABLE mssql_db.dbo.{new_table_name} AS
        SELECT * FROM accounts_to_delete_df;
    """)
    log.info(f"[Completed upload accounts to delete to mssql table: {new_table_name}]")

# trim down to only Id column then write df to csv
input_file = "./CSV/INPUTS/migrated_accounts_to_delete.csv"
accounts_to_delete_df = accounts_to_delete_df[['Id']]
accounts_to_delete_df.to_csv(input_file, index = False)

#-------------------------------------------------------------------------------
# Step 4. Use sf cli to upload csv data into sf org to delete accounts
#-------------------------------------------------------------------------------

# sf data delete bulk --sobject Account --file path/to/delete-accounts.csv --target-org my-org-alias --wait 10
# set record type to be deleted
record_type = "Account"

# create sf cli delete command parameters
command = [
    "sf",
    "data",
    "delete",
    "bulk",
    "--sobject",
    f"{record_type}",
    "--target-org",
    f"{org}",
    "--file",
    f"{input_file}",
    "--wait",
    "10",
    "--json"
]

# Execute the command
log.info(f"[Executing sf cli delete command on org: {org} for record type: {record_type}]")
result = subprocess.run(
    command,
    capture_output=True,
    text=True,
    shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
)
log.info(f"[Completed sf cli delete command on org: {org} for record type: {record_type}]")

# Check if the command succeeded
if result.returncode == 0:
  log.info(f"[Command succeeded {result.stdout}]")
  response = json.loads(result.stdout)
  job_id = response['result']['jobInfo']['id']
else:
  log.exception(f"[Command failed: {result.stderr or result.stdout}]")
  response = json.loads(result.stdout)
  job_id = response['data']['jobId']
#-------------------------------------------------------------------------------
# Step 5. Retrieve delete job results using job_id.
#-------------------------------------------------------------------------------

# retrieve results of delete
# get result of job
command = [
      "sf",
      "data",
      "bulk",
      "results",
      "--job-id",
      f"{job_id}",
      "--target-org",
      f"{org}",
      "--json",
]
log.info(f"[Retrieving job results for insert on job: {job_id}]")
result = subprocess.run(
    command,
    capture_output=True,
    text=True,
    shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
)
log.info(f"[Retrieved job results for delete on job: {job_id}]")
# check if job retrieval worked
if result.returncode == 0:
  log.info("[Job results retrieval succeeded]")
else:
  log.exception(f"[Job results retrieval contains error: {result.stderr or result.stdout}]")

#-------------------------------------------------------------------------------
#  Step 6. Upload both success and failure results to mssql db.
#-------------------------------------------------------------------------------

# create tables to report results of delete
# dump results into json formatted dict
response = json.loads(result.stdout)
# get results of job
result_data = response.get("result", {})

# SF CLI typically returns file paths or filenames in 'result'
success_file = result_data.get("successFilePath") or f"{job_id}_success.csv"
failed_file = result_data.get("failedFilePath") or f"{job_id}_failed.csv"

# set up new filenames for success and fallout csv
success_filename = "./CSV/RESULTS/delete_migrated_account_success.csv"
fallout_filename = "./CSV/RESULTS/delete_migrated_account_fallout.csv"

# check if success file exists, if so move csv to appropriate folder then upload to mssql
if os.path.exists(success_file):
    log.info(f"[Move success csv to new location for job: {job_id}]")
    df_success = pd.read_csv(success_file)
    # remove csv with job id from current directory after placing in new subfolder
    os.remove(success_file)
    # check the file is not empty
    if not df_success.empty:
        df_success.to_csv(success_filename, index = False)
        # get success csv file path
        csv_path = "CSV/RESULTS/delete_migrated_account_success.csv"
        # set new table name to upload success report to
        # irs = insert report success
        new_table_name = "rds_deleted_accounts"
        #check if table exists
        table_exists = connection.execute(f"""
            SELECT COUNT(*)
        FROM mssql_scan('mssql_db', '
            SELECT 1
            FROM sys.tables t
            JOIN sys.schemas s ON t.schema_id = s.schema_id
            WHERE s.name = ''dbo'' AND t.name = ''{new_table_name}''
        ')
        """).fetchone()[0] > 0
        # if table exists
        if table_exists:
            log.info(f"[Upload success csv to mssql table: {new_table_name}]")
            connection.execute(f"""
                INSERT INTO mssql_db.dbo.{new_table_name}
                SELECT src.*
                FROM read_csv('{csv_path}', auto_detect=True) AS src
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM mssql_db.dbo.{new_table_name} AS tgt
                    WHERE tgt.sf__Id = src.sf__Id
                );
            """)
            log.info(f"[Completed upload success csv to mssql table: {new_table_name}]")
        # if table does not exist
        if not table_exists:
            # upload file to mssql
            log.info(f"[Upload success csv to mssql table: {new_table_name}]")
            connection.execute(f"""
                CREATE OR REPLACE TABLE mssql_db.dbo.{new_table_name} AS
                SELECT * FROM read_csv('{csv_path}');
            """)
            log.info(f"[Completed upload success csv to mssql table: {new_table_name}]")
# check if fallout file exists, if so move csv to appropriate folder then upload to mssql
if os.path.exists(failed_file):
    log.info(f"[Move fallout csv to new location for job: {job_id}]")
    df_fallout = pd.read_csv(failed_file)
    # remove csv with job id from current directory after placing in new subfolder
    os.remove(failed_file)
    # check the file is not empty
    if not df_fallout.empty:
        df_fallout.to_csv(fallout_filename, index = False)
        # get success csv file path
        csv_path = "CSV/RESULTS/delete_migrated_account_fallout.csv"
        # set new table name to upload fallout report to
        # irf = insert report fallout
        new_table_name = "rdf_deleted_accounts"
        #check if table exists
        table_exists = connection.execute(f"""
            SELECT COUNT(*)
        FROM mssql_scan('mssql_db', '
            SELECT 1
            FROM sys.tables t
            JOIN sys.schemas s ON t.schema_id = s.schema_id
            WHERE s.name = ''dbo'' AND t.name = ''{new_table_name}''
        ')
        """).fetchone()[0] > 0
        # if table exists
        if table_exists:
            # upload file to mssql
            log.info(f"[Upload fallout csv to mssql table: {new_table_name}]")
            connection.execute(f"""
                INSERT INTO mssql_db.dbo.{new_table_name}
                SELECT src.*
                FROM read_csv('{csv_path}', auto_detect=True) AS src
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM mssql_db.dbo.{new_table_name} AS tgt
                    WHERE tgt.sf__Id = src.sf__Id
                );
            """)
            log.info(f"[Completed upload fallout csv to mssql table: {new_table_name}]")
        # if table does not exist
        if not table_exists:
            # upload file to mssql
            log.info(f"[Upload fallout csv to mssql table: {new_table_name}]")
            connection.execute(f"""
                CREATE OR REPLACE TABLE mssql_db.dbo.{new_table_name} AS
                SELECT * FROM read_csv('{csv_path}');
            """)
            log.info(f"[Completed upload fallout csv to mssql table: {new_table_name}]")

#-------------------------------------------------------------------------------
# Step 7. Choose which reporting tables to purge:
#         insert, update, and delete tables for accounts
#-------------------------------------------------------------------------------

# stop script and request input whether to purge insert reporting scripts
purge_insert_records = confirm_continue("Purge all insert reporting tables (y/n): ")

if purge_insert_records:
    # purge account reporting tables in mssql
    irs_migrated_accounts_table = "ris_migrated_accounts"
    log.info(f"[Purging records from mssql table: {irs_migrated_accounts_table}]")
    connection.execute(f"""
        TRUNCATE TABLE mssql_db.dbo.{irs_migrated_accounts_table}
    """)
    log.info(f"[Completed purging records from mssql table: {irs_migrated_accounts_table}]")

    irf_migrated_accounts_table = "rif_migrated_accounts"
    log.info(f"[Purging records from mssql table: {irf_migrated_accounts_table}]")
    connection.execute(f"""
        TRUNCATE TABLE mssql_db.dbo.{irf_migrated_accounts_table}
    """)
    log.info(f"[Completed purging records from mssql table: {irf_migrated_accounts_table}]")

    plr_accounts_already_loaded_table = "plr_accounts_already_loaded"
    log.info(f"[Purging records from mssql table: {plr_accounts_already_loaded_table}]")
    connection.execute(f"""
        TRUNCATE TABLE mssql_db.dbo.{plr_accounts_already_loaded_table}
    """)
    log.info(f"[Completed purging records from mssql table: {plr_accounts_already_loaded_table}]")

    plr_accounts_to_insert_table = "plr_accounts_to_insert"
    log.info(f"[Purging records from mssql table: {plr_accounts_to_insert_table}]")
    connection.execute(f"""
        TRUNCATE TABLE mssql_db.dbo.{plr_accounts_to_insert_table}
    """)
    log.info(f"[Completed purging records from mssql table: {plr_accounts_to_insert_table}]")


# stop script and request input whether to purge update reporting scripts
purge_update_records = confirm_continue("Purge all update reporting tables (y/n): ")

if purge_update_records:
    plr_accounts_to_update_table = "plr_accounts_to_update"
    log.info(f"[Purging records from mssql table: {plr_accounts_to_update_table}]")
    connection.execute(f"""
        TRUNCATE TABLE mssql_db.dbo.{plr_accounts_to_update_table}
    """)
    log.info(f"[Completed purging records from mssql table: {plr_accounts_to_update_table}]")

    urf_accounts_to_update_table = "ruf_migrated_accounts"
    log.info(f"[Purging records from mssql table: {urf_accounts_to_update_table}]")
    connection.execute(f"""
        TRUNCATE TABLE mssql_db.dbo.{urf_accounts_to_update_table}
    """)
    log.info(f"[Completed purging records from mssql table: {urf_accounts_to_update_table}]")

    urs_accounts_to_update_table = "rus_migrated_accounts"
    log.info(f"[Purging records from mssql table: {urs_accounts_to_update_table}]")
    connection.execute(f"""
        TRUNCATE TABLE mssql_db.dbo.{urs_accounts_to_update_table}
    """)
    log.info(f"[Completed purging records from mssql table: {urs_accounts_to_update_table}]")


# stop script and request input whether to purge update reporting scripts
purge_delete_records = confirm_continue("Purge all delete reporting tables (y/n): ")

if purge_delete_records:
    plr_accounts_to_update_table = "plr_accounts_to_delete"
    log.info(f"[Purging records from mssql table: {plr_accounts_to_update_table}]")
    connection.execute(f"""
        TRUNCATE TABLE mssql_db.dbo.{plr_accounts_to_update_table}
    """)
    log.info(f"[Completed purging records from mssql table: {plr_accounts_to_update_table}]")

    urf_accounts_to_update_table = "rdf_migrated_accounts"
    log.info(f"[Purging records from mssql table: {urf_accounts_to_update_table}]")
    connection.execute(f"""
        TRUNCATE TABLE mssql_db.dbo.{urf_accounts_to_update_table}
    """)
    log.info(f"[Completed purging records from mssql table: {urf_accounts_to_update_table}]")

    urs_accounts_to_update_table = "rds_migrated_accounts"
    log.info(f"[Purging records from mssql table: {urs_accounts_to_update_table}]")
    connection.execute(f"""
        TRUNCATE TABLE mssql_db.dbo.{urs_accounts_to_update_table}
    """)
    log.info(f"[Completed purging records from mssql table: {urs_accounts_to_update_table}]")
