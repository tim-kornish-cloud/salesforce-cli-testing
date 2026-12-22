"""
Author: Timothy Kornish
Created Date: December 18, 2026
Description:
             Step 1. Set up connection to mssql.
             Step 2. Query records from staging table with duckdb
                     and load results into pandas dataframe.
             Step 3. Add row that should fallout to test failure response
             Step 4. Query accounts in saleforce
             Step 5. Find already loaded accounts, upload report to mssql
             Step 6. Find delta net new accounts to upload
             Step 7. Process results from df to CSV.
             Step 8. Use sf cli to upload csv data into sf org.
             Step 9. Retrieve results using job_id.
             Step 10. Upload both success and failure results to mssql db.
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
# used to check if filepath for job result csv exists before moving data to
# appropriate folder and uploading results back to mssql
# used to pull .env variables into script for login
import os
from dotenv import load_dotenv
# use json to parse stdout from cli operations
import json
# use sys to exit script if fatal error in process
import sys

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
connection.sql(f"ATTACH 'Server={mssql_server};Database={mssql_database};Trusted_Connection={mssql_trusted_connection};Encrypt=yes;TrustServerCertificate=yes' AS mssql_db (TYPE mssql);")

#-------------------------------------------------------------------------------
# Step 2. query records from staging table with duckdb
#         and load results into pandas dataframe.
#-------------------------------------------------------------------------------

# query records from staging account table: SF_CPQ_STG_Accounts
# load results into pandas dataframe
log.info(f"[Query account records from database table: {mssql_database}.{mssql_table}]")
accounts_df = connection.sql(f"""
SELECT
    Name,
    Account_Number_External_ID__c,
    CASE
        WHEN Migrated_Record__c IN ('1', 'true', 'TRUE') THEN TRUE
        WHEN Migrated_Record__c IN ('0', 'false', 'FALSE') THEN FALSE
        ELSE NULL
    END AS Migrated_Record__c
FROM mssql_db.dbo.{mssql_table}
ORDER BY Account_Number_External_ID__c
LIMIT 30;
""").df()

# check if there are accounts to insert, if blank exit script
if accounts_df.empty:
    log.info(f"[No accounts to insert found in: {mssql_database}.{mssql_table}]")
    log.info(f"[Exiting script]")
    sys.exit()


#-------------------------------------------------------------------------------
# Step 3. Add row that should fallout to test failure response
#-------------------------------------------------------------------------------
log.info(f"[Add row to accounts df that will fail insert for testing.]")
# add another row that should fail on upload.
failing_row = pd.DataFrame([{"Name" : "failing row account",
                             "Account_Number_External_ID__c" : "1",
                             "Migrated_Record__c" : "asdf"}])

accounts_df = pd.concat([accounts_df, failing_row], ignore_index=True)

#-------------------------------------------------------------------------------
# Step 4. query accounts in saleforce
#-------------------------------------------------------------------------------

# set sf org to query accounts from
org = "RCA-testing"
# set query of accounts with field to perform join on
query = "SELECT Id, Account_Number_External_ID__c FROM Account WHERE Account_Number_External_ID__c != null"
# set output file for accounts currently in salesforce org
loaded_accounts_file = "./CSV/OUTPUTS/accounts_in_salesforce.csv"

# setup command to query records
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
    f"{loaded_accounts_file}"
]

# Execute the command
log.info(f"[Querying Accounts records from org: {org}]")
result = subprocess.run(
    command,
    capture_output=True,
    text=True,
    shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
)
log.info(f"[completed querying Accounts records from org: {org}]")

# Check if the command succeeded
if result.returncode == 0:
  log.info("[Command succeeded]")
else:
  log.exception(f"[Command failed: {result.stderr or result.stdout}]")

#-------------------------------------------------------------------------------
# Step 5. find already loaded accounts, upload report to mssql
#-------------------------------------------------------------------------------

# loaded accounts csv
loaded_accounts_file = "CSV/OUTPUTS/accounts_in_salesforce.csv"
file_path = f"./{loaded_accounts_file}"

log.info(f"[Check any records with external id already exist sf org: {org}]")
# check if longer than 2 for the line break
if not os.path.getsize(file_path) > 2:
    accounts_already_loaded_df = pd.DataFrame()
if os.path.getsize(file_path) > 2:
    accounts_already_loaded_df = connection.sql(f"""
    SELECT
        sf_acc.*
    FROM accounts_df
    INNER JOIN '{loaded_accounts_file}' AS sf_acc
    ON accounts_df.Account_Number_External_ID__c = sf_acc.Account_Number_External_ID__c
    """).df()

# report table Name
# plr  = Pre-load report
new_table_name = "plr_accounts_already_loaded"

log.info(f"[Check if table already exists: {new_table_name}]")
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
    # truncate table if df is empty, purge previous run results
    if accounts_already_loaded_df.empty:
        log.info(f"[Purging records from mssql table: {new_table_name}]")
        connection.execute(f"""
            TRUNCATE TABLE mssql_db.dbo.{new_table_name}
        """)
        log.info(f"[Completed purging records from mssql table: {new_table_name}]")
    # if accounts are already loaded, add to reporting table
    if not accounts_already_loaded_df.empty:
        log.info(f"[Upload accounts already in sf to mssql table: {new_table_name}]")
        connection.execute(f"""
            INSERT INTO mssql_db.dbo.{new_table_name}
            SELECT src.*
            FROM read_csv('{loaded_accounts_file}', auto_detect=True) AS src
            WHERE NOT EXISTS (
                SELECT 1
                FROM mssql_db.dbo.{new_table_name} AS tgt
                WHERE tgt.Account_Number_External_ID__c = src.Account_Number_External_ID__c
            );
        """)
        log.info(f"[Completed upload success csv to mssql table: {new_table_name}]")
# if table does not exist
if not table_exists:
    if accounts_already_loaded_df.empty:
        # do nothing
        log.info(f"[No accounts to load to: {new_table_name}]")
    if not accounts_already_loaded_df.empty:
        # upload file to mssql
        log.info(f"[Upload success csv to mssql table: {new_table_name}]")
        connection.execute(f"""
            CREATE OR REPLACE TABLE mssql_db.dbo.{new_table_name} AS
            SELECT * FROM read_csv('{loaded_accounts_file}');
        """)
        log.info(f"[Completed upload success csv to mssql table: {new_table_name}]")

#-------------------------------------------------------------------------------
# Step 6. Find delta net new accounts to upload
#-------------------------------------------------------------------------------

# find delta of new accounts to upload into salesforce
log.info(f"[Isolate delta of new Accounts to be inserted]")
if accounts_already_loaded_df.empty:
    accounts_to_insert_df = accounts_df
if not accounts_already_loaded_df.empty:
    accounts_to_insert_df = connection.sql(f"""
    SELECT
        accounts_df.*
    FROM accounts_df
    ANTI JOIN '{loaded_accounts_file}' AS sf_acc
    ON accounts_df.Account_Number_External_ID__c = sf_acc.Account_Number_External_ID__c
    """).df()
    log.info(f"[Completed isolation delta of new Accounts to be inserted]")

# report table Name
# plr  = Pre-load report
new_table_name = "plr_accounts_to_insert"

# truncate table if df is empty, purge previous run results
if accounts_to_insert_df.empty:
    log.info(f"[Purging records from mssql table: {new_table_name}]")
    connection.execute(f"""
        TRUNCATE TABLE mssql_db.dbo.{new_table_name}
    """)
    log.info(f"[Completed purging records from mssql table: {new_table_name}]")

# confirm there are migration accounts already loaded before reporting to mssql
if not accounts_to_insert_df.empty:
    # upload report of accounts already loaded to mssql
    log.info(f"[Upload accounts to insert to mssql table: {new_table_name}]")
    connection.execute(f"""
        CREATE OR REPLACE TABLE mssql_db.dbo.{new_table_name} AS
        SELECT * FROM accounts_to_insert_df;
    """)
    log.info(f"[Completed upload accounts to insert to mssql table: {new_table_name}]")

#-------------------------------------------------------------------------------
# Step 7. process results from df to CSV.
#-------------------------------------------------------------------------------

# set up csv filename to be uploaded to salesforce
csv_file_name = "./CSV/INPUTS/accounts_to_insert.csv"
# load dataframe into CSV
log.info(f"[Output query results to : {csv_file_name}]")
# remove index column from csv, otherwise will throw an error when attempting to upload to salesforce
accounts_to_insert_df.to_csv(csv_file_name, index = False)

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

# set path of csv for duckdb to read
accounts_to_insert_csv = "CSV/INPUTS/accounts_to_insert.csv"

# I think the below is already ran above and is redundant
# ran a single test and seems to work without it.

# # if table exists
# if table_exists:
#     # truncate table if df is empty, purge previous run results
#     if accounts_to_insert_df.empty:
#         log.info(f"[Purging records from mssql table: {new_table_name}]")
#         connection.execute(f"""
#             TRUNCATE TABLE mssql_db.dbo.{new_table_name}
#         """)
#         log.info(f"[Completed purging records from mssql table: {new_table_name}]")
#     if not accounts_to_insert_df.empty:
#         log.info(f"[Upload success csv to mssql table: {new_table_name}]")
#         connection.execute(f"""
#             INSERT INTO mssql_db.dbo.{new_table_name}
#             SELECT src.*
#             FROM read_csv('{accounts_to_insert_csv}', auto_detect=True) AS src
#             WHERE NOT EXISTS (
#                 SELECT 1
#                 FROM mssql_db.dbo.{new_table_name} AS tgt
#                 WHERE tgt.Account_Number_External_ID__c = src.Account_Number_External_ID__c
#             );
#         """)
#         log.info(f"[Completed upload success csv to mssql table: {new_table_name}]")
# # if table does not exist
# if not table_exists:
#     if accounts_to_insert_df.empty:
#         # do nothing
#         pass
#     if not accounts_to_insert_df.empty:
#         # upload file to mssql
#         log.info(f"[Upload success csv to mssql table: {new_table_name}]")
#         connection.execute(f"""
#             CREATE OR REPLACE TABLE mssql_db.dbo.{new_table_name} AS
#             SELECT * FROM read_csv('{accounts_to_insert_csv}');
#         """)
#         log.info(f"[Completed upload success csv to mssql table: {new_table_name}]")

#-------------------------------------------------------------------------------
# Step 8. use sf cli to upload csv data into sf org.
#-------------------------------------------------------------------------------

# upload csv into salesforce through cli
# sf data import bulk --file CSV/INPUTS/upload_accounts.csv --sobject Account --target-org RCA-testing --wait 10
org = "RCA-testing"
# set record type to be inserted
record_type = "Account"

# set up list of commands to execute with sf cli
command = [
    "sf",
    "data",
    "import",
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
log.info(f"[Executing sf cli command on org: {org}, Upload new Accounts]")
result = subprocess.run(
    command,
    capture_output=True,
    text=True,
    shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
)
log.info(f"[Completed sf cli command on org: {org}, Upload new Accounts]")

# Check if the command succeeded
if result.returncode == 0:
  log.info("[Upload succeeded]")
  response = json.loads(result.stdout)
  job_id = response['result']['jobId']
else:
  log.exception(f"[Upload contains error: {result.stderr or result.stdout}]")
  response = json.loads(result.stdout)
  job_id = response['data']['jobId']

#-------------------------------------------------------------------------------
# Step 9. retrieve results using job_id.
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
# Step 10. Upload both success and failure results to mssql db.
#-------------------------------------------------------------------------------

# dump results into json formatted dict
response = json.loads(result.stdout)
# get results of job
result_data = response.get("result", {})

# SF CLI typically returns file paths or filenames in 'result'
success_file = result_data.get("successFilePath") or f"{job_id}_success.csv"
failed_file = result_data.get("failedFilePath") or f"{job_id}_failed.csv"

# set up new filenames for success and fallout csv
success_filename = "./CSV/RESULTS/insert_migrated_account_success.csv"
fallout_filename = "./CSV/RESULTS/insert_migrated_account_fallout.csv"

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
        csv_path = "CSV/RESULTS/insert_migrated_account_success.csv"
        # set new table name to upload success report to
        # irs = insert report success
        new_table_name = "ris_migrated_accounts"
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
                    WHERE tgt.Account_Number_External_ID__c = src.Account_Number_External_ID__c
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
        csv_path = "CSV/RESULTS/insert_migrated_account_fallout.csv"
        # set new table name to upload fallout report to
        # irf = insert report fallout
        new_table_name = "rif_migrated_accounts"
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
                    WHERE tgt.Account_Number_External_ID__c = src.Account_Number_External_ID__c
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
