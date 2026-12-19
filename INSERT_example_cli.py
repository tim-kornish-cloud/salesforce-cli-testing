"""
Author: Timothy Kornish
Created Date: December 18, 2026
Description: set up connection to mssql.
             query records from staging table with duckdb.
             load results into pandas dataframe.
             process results from df to CSV.
             use sf cli to upload csv data into sf org.
             retrieve results using job_id.
             upload both success and failure results to mssql db.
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
import os
# used to pull .env variables into script for login
from dotenv import load_dotenv
# use json to parse stdout from cli operations
import json
# use sys to exit script if fatal error in process
import sys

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

# set up csv filename to be uploaded to salesforce
csv_file_name = "./CSV/INPUTS/upload_accounts.csv"

# install mssql to duck db from community
# Ensure "FROM community" is explicitly included
connection.sql("FORCE INSTALL mssql FROM community; LOAD mssql;")

# attach mssql to duckdb
connection.sql(f"ATTACH 'Server={mssql_server};Database={mssql_database};Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes' AS mssql_db (TYPE mssql);")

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
LIMIT 5;
""").df()

# add another row that should fail on upload.
failing_row = pd.DataFrame([{"Name" : "failing row account",
                             "Account_Number_External_ID__c" : "1",
                             "Migrated_Record__c" : "asdf"}])

accounts_df = pd.concat([accounts_df, failing_row], ignore_index=True)

# load dataframe into CSV
log.info(f"[Output query results to : {csv_file_name}]")
# remove index column from csv, otherwise will throw an error when attempting to upload to salesforce
accounts_df.to_csv(csv_file_name, index = False)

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
log.info(f"[executing sf cli command on org: {org}]")
result = subprocess.run(
    command,
    capture_output=True,
    text=True,
    shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
)
log.info(f"[completed sf cli command on org: {org}]")

# Check if the command succeeded
if result.returncode == 0:
  log.info("[Command succeeded]")
  response = json.loads(result.stdout)
  job_id = response['result']['jobId']
else:
  log.exception(f"[Command failed: {result.stderr or result.stdout}]")
  response = json.loads(result.stdout)
  job_id = response['data']['jobId']

# response = json.loads(result.stdout)
# job_id = response['result']['jobId']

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
log.info(f"[retrieving job results for insert on job: {job_id}]")
result = subprocess.run(
    command,
    capture_output=True,
    text=True,
    shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
)
log.info(f"[retrieved job results for insert on job: {job_id}]")

if result.returncode == 0:
  log.info("[Command succeeded]")
else:
  log.exception(f"[Command failed: {result.stderr or result.stdout}]")

response = json.loads(result.stdout)

print(response)

result_data = response.get("result", {})
job_info = result_data.get("jobInfo", {})

# SF CLI typically returns file paths or filenames in 'result'
success_file = result_data.get("successFilePath") or f"{job_id}_success.csv"
failed_file = result_data.get("failedFilePath") or f"{job_id}_failed.csv"

# set up new filenames for success and fallout csv
success_filename = "./CSV/RESULTS/insert_migrated_account_success.csv"
fallout_filename = "./CSV/RESULTS/insert_migrated_account_fallout.csv"

if os.path.exists(success_file):
    df_success = pd.read_csv(success_file)
    df_success.to_csv(success_filename, index = False)
    # remove csv with job id from current directory after placing in new subfolder
    os.remove(success_file)

    # upload file to mssql
    csv_path = "CSV/RESULTS/insert_migrated_account_success.csv"
    new_table_name = "report_success_insert_migrated_accounts"
    connection.execute(f"""
        CREATE OR REPLACE TABLE mssql_db.dbo.{new_table_name} AS
        SELECT * FROM read_csv('{csv_path}');
    """)

if os.path.exists(failed_file):
    df_fallout = pd.read_csv(failed_file)
    if not df_fallout.empty:
        df_fallout.to_csv(fallout_filename, index = False)
        os.remove(failed_file)

        # upload file to mssql
        csv_path = "CSV/RESULTS/insert_migrated_account_fallout.csv"
        new_table_name = "report_fallout_insert_migrated_accounts"
        connection.execute(f"""
            CREATE OR REPLACE TABLE mssql_db.dbo.{new_table_name} AS
            SELECT * FROM read_csv('{csv_path}');
        """)
