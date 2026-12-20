"""
Author: Timothy Kornish
Created Date: December 18, 2026
Description: Query account records for deletion from salesforce on condition where Migrated_Record__c = True.
             output results to csv.
             load csv into pandas dataframe.
             save df to new csv.
             upload csv through sf cli for deletion.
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

# set up query of migrated records to export into csv from salesforce
query = "SELECT Id FROM Account WHERE Migrated_Record__c = true"
# select to query records from
org = "RCA-testing"
# set up filename of where to store Ids for records to be deleted
input_file = "./CSV/INPUTS/migrated_accounts_to_delete.csv"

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
    f"{input_file}"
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
log.info(f"[executing sf cli delete command on org: {org} for record type: {record_type}]")
result = subprocess.run(
    command,
    capture_output=True,
    text=True,
    shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
)
log.info(f"[completed sf cli delete command on org: {org} for record type: {record_type}]")

# print(result)
# print("\n------\n")
response = json.loads(result.stdout)
# print(response)
# print("\n------\n")
# print(response['result'])
# print("\n------\n")
# print(response['result']['jobInfo'])
# print("\n------\n")
# print(response['result']['jobInfo']['id'])

# Check if the command succeeded
if result.returncode == 0:
  log.info("Command succeeded")
else:
  log.exception(f"Command failed: {result.stderr or result.stdout}")



# purge account reporting tables in mssql
irs_migrated_accounts_table = "irs_migrated_accounts"
log.info(f"[Purging records from mssql table: {irs_migrated_accounts_table}]")
connection.execute(f"""
    TRUNCATE TABLE mssql_db.dbo.{irs_migrated_accounts_table}
""")
log.info(f"[Completed purging records from mssql table: {irs_migrated_accounts_table}]")

irf_migrated_accounts_table = "irf_migrated_accounts"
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
