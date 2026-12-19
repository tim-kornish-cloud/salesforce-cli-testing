"""
Author: Timothy Kornish
Created Date: December 18, 2026
Description: set up connection to mssql.
             query records from staging table with duckdb.
             load results into pandas dataframe.
             process results from df to CSV.
             use sf cli to upload csv data into sf org.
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

print(result)



# Check if the command succeeded
if result.returncode == 0:
  log.info("[Command succeeded]")
else:
  log.exception(f"[Command failed: {result.stderr or result.stdout}]")
