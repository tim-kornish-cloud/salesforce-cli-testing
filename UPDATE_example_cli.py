"""
Author: Timothy Kornish
Created Date: December 18, 2026
Description:
             Step 1. set up connection to mssql.
             Step 2. Query migrated accounts to update from sf org
             Step 3. Join sf migrated accounts with mssql db accounts to pull in fields to update
             Step 4. Add row that should fallout to test failure response
             Step 5. Upload accounts to update to pre load reporting table
             Step 6. Upload accounts to sf cli to perform update
             Step 7. retrieve results from update using job_id.
             Step 8. Upload both success and failure results to mssql db.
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

# initialize the console logging to aid in time estimate of execution scripts
coloredlogs.install()

#-------------------------------------------------------------------------------
# Step 1. set up connection to mssql.
#-------------------------------------------------------------------------------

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
# Step 2. Query migrated accounts from sf org to update
#-------------------------------------------------------------------------------

# set up query of migrated records to export into csv from salesforce
query = "SELECT Id, Account_Number_External_ID__c FROM Account WHERE Migrated_Record__c = true"
# select to query records from
org = "RCA-testing"
# set up filename of where to store Ids for records to be deleted
output_file = "./CSV/OUTPUTS/migrated_accounts_to_update.csv"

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
log.info(f"[Query migrated records from org: {org}]")
result = subprocess.run(
    command,
    capture_output=True,
    text=True,
    shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
)
log.info(f"[Completed query of migrated records from org: {org}]")

# Check if the command succeeded
if result.returncode == 0:
  log.info("[Command succeeded]")
else:
  log.exception(f"[Command failed: {result.stderr or result.stdout}]")

#-------------------------------------------------------------------------------
# Step 3. Join sf migrated accounts with mssql db accounts to pull in fields to update
#-------------------------------------------------------------------------------

# query records from staging account table: SF_CPQ_STG_Accounts
# load results into pandas dataframe
log.info(f"[Query account records from database table: {mssql_database}.{mssql_table}]")
accounts_to_update_df = connection.sql(f"""
SELECT
    sf_acc.Id,
    mssql_acc.AnnualRevenue
FROM mssql_db.dbo.{mssql_table} as mssql_acc
INNER JOIN 'CSV/OUTPUTS/migrated_accounts_to_update.csv' AS sf_acc
ON mssql_acc.Account_Number_External_ID__c = sf_acc.Account_Number_External_ID__c
""").df()

# check if there are any accounts to update:
if accounts_to_update_df.empty:
    log.info(f"[No accounts to update found in sf org: {org}.]")
    log.info(f"[Exiting script]")
    sys.exit()

#-------------------------------------------------------------------------------
# Step 4. Add row that should fallout to test failure response
#-------------------------------------------------------------------------------

log.info(f"[Add row to accounts df that will fail insert for testing.]")
# add another row that should fail on upload.
failing_row = pd.DataFrame([{"Id" : "not a sf Id",
                             "AnnualRevenue" : "asfd"}])

accounts_to_update_df = pd.concat([accounts_to_update_df, failing_row], ignore_index=True)

#-------------------------------------------------------------------------------
# Step 5. Upload accounts to update to pre load reporting table
#-------------------------------------------------------------------------------

# check if accounts_to_update_df is empty
update_table_name = "plr_accounts_to_update"
# if empty log df is empty, exit script
table_exists = connection.execute(f"""
    SELECT COUNT(*)
    FROM mssql_scan('mssql_db', '
    SELECT 1
    FROM sys.tables t
    JOIN sys.schemas s ON t.schema_id = s.schema_id
    WHERE s.name = ''dbo'' AND t.name = ''{update_table_name}''
')
""").fetchone()[0] > 0

# create or replace existing plr_accounts_to_update table
log.info(f"[Upload fallout csv to mssql table: {update_table_name}]")
connection.execute(f"""
    CREATE OR REPLACE TABLE mssql_db.dbo.{update_table_name} AS
    SELECT * FROM accounts_to_update_df;
""")
log.info(f"[Completed upload fallout csv to mssql table: {update_table_name}]")

#-------------------------------------------------------------------------------
# Step 6. Upload accounts to sf cli to perform update
#-------------------------------------------------------------------------------

# set up csv filename to be uploaded to salesforce
csv_file_name = "./CSV/INPUTS/upload_accounts_to_update.csv"
# load dataframe into CSV
log.info(f"[Output csv file of account with joined fields for update: {csv_file_name}]")
# remove index column from csv, otherwise will throw an error when attempting to upload to salesforce
accounts_to_update_df.to_csv(csv_file_name, index = False)

# sf data update bulk --file path/to/records.csv --sobject Account --target-org my-org-alias --wait 10
# set record type to be updated
record_type = "Account"

# set up list of commands to execute with sf cli
command = [
    "sf",
    "data",
    "update",
    "bulk",
    "--file",
    f"{csv_file_name}",
    "--sobject",
    f"{record_type}",
    "--target-org",
    f"{org}",
    "--wait",
    "10",
    "--json"
]

# Execute the command
log.info(f"[Executing upadte of Accounts sf cli command on org: {org}]")
result = subprocess.run(
    command,
    capture_output=True,
    text=True,
    shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
)
log.info(f"[Completed update of Accounts sf cli command on org: {org}]")

# Check if the command succeeded
if result.returncode == 0:
  log.info(f"[Command succeeded: {result.stdout}]")
  # get job id from sf cli update job
  response = json.loads(result.stdout)
  job_id = response['result']['jobId']
else:
  log.exception(f"[Command failed: {result.stderr or result.stdout}]")
  # get job id from sf cli update job
  response = json.loads(result.stdout)
  job_id = response['data']['jobId']

#-------------------------------------------------------------------------------
# Step 7. retrieve results from update using job_id.
#-------------------------------------------------------------------------------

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
log.info(f"[Retrieved job results for insert on job: {job_id}]")
# check if job retrieval worked
if result.returncode == 0:
  log.info("[Job results retrieval succeeded]")
else:
  log.exception(f"[Job results retrieval contains error: {result.stderr or result.stdout}]")

#-------------------------------------------------------------------------------
# Step 8. Upload both success and failure results to mssql db.
#-------------------------------------------------------------------------------

# dump results into json formatted dict
response = json.loads(result.stdout)
# get results of job
result_data = response.get("result", {})

# SF CLI typically returns file paths or filenames in 'result'
success_file = result_data.get("successFilePath") or f"{job_id}_success.csv"
failed_file = result_data.get("failedFilePath") or f"{job_id}_failed.csv"

# set up new filenames for success and fallout csv
success_filename = "./CSV/RESULTS/update_migrated_account_success.csv"
fallout_filename = "./CSV/RESULTS/update_migrated_account_fallout.csv"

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
        csv_path = "CSV/RESULTS/update_migrated_account_success.csv"
        # set new table name to upload success report to
        # irs = update report success
        new_table_name = "rus_migrated_accounts"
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
        csv_path = "CSV/RESULTS/update_migrated_account_fallout.csv"
        # set new table name to upload fallout report to
        # irf = update report fallout
        new_table_name = "ruf_migrated_accounts"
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
