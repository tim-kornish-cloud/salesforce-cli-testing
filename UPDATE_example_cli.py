"""
Author: Timothy Kornish
Created Date: December 18, 2026
Description: Query account records for update from salesforce on condition where Migrated_Record__c = True.
             output results to csv.
             connect duckdb to mssql.
             query account records from mssql with fields to update in salesforce.
             join mssql accounts with salesforce csv output accounts on Account_Number_External_ID__c.
             only retain salesforce Id and fields to be updated.
             convert SF Id and update fields to a csv.
             upload csv to salesforce on sf cli update command.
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
log.info(f"[executing sf cli query command on org: {org}]")
result = subprocess.run(
    command,
    capture_output=True,
    text=True,
    shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
)
log.info(f"[completed sf cli query command on org: {org}]")

# Check if the command succeeded
if result.returncode == 0:
  log.info("Command succeeded")
else:
  log.exception(f"Command failed: {result.stderr or result.stdout}")


# establish duck db connection
connection = duckdb.connect()

# Loads variables from .env into the environment
load_dotenv()

# set up env variables as script variables
mssql_server = os.getenv("MSSQL_SERVER")
mssql_database = os.getenv("MSSQL_RCA_DATABASE")
mssql_trusted_connection = os.getenv("MSSQL_TRUSTED_CONNECTION")
mssql_table = "SF_CPQ_STG_Accounts"

# install mssql to duck db from community
# Ensure "FROM community" is explicitly included
connection.sql("FORCE INSTALL mssql FROM community; LOAD mssql;")

# attach mssql to duckdb
connection.sql(f"ATTACH 'Server={mssql_server};Database={mssql_database};Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes' AS mssql_db (TYPE mssql);")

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

print(accounts_to_update_df.head())


# set up csv filename to be uploaded to salesforce
csv_file_name = "./CSV/INPUTS/upload_accounts_to_update.csv"
# load dataframe into CSV
log.info(f"[Output csv file of account with joined fields : {csv_file_name}]")
# remove index column from csv, otherwise will throw an error when attempting to upload to salesforce
accounts_to_update_df.to_csv(csv_file_name, index = False)

# sf data update bulk --file path/to/records.csv --sobject Account --target-org my-org-alias --wait 10

# set record type to be inserted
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
    "--json"
]

# Execute the command
log.info(f"[executing upadte sf cli command on org: {org}]")
result = subprocess.run(
    command,
    capture_output=True,
    text=True,
    shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
)
log.info(f"[completed update sf cli command on org: {org}]")

print(result)
print("\n------\n")
response = json.loads(result.stdout)
print(response)
print("\n------\n")
print(response['result'])
print("\n------\n")
print(response['result']['jobInfo'])
print("\n------\n")
print(response['result']['jobInfo']['id'])

# Check if the command succeeded
if result.returncode == 0:
  log.info("[Command succeeded]")
else:
  log.exception(f"[Command failed: {result.stderr or result.stdout}]")
