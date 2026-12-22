"""
Author: Timothy Kornish
Created Date: December 21, 2026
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
# pull in utility classes to use duckdb
from duckdb_sf_cli_utilities import SF_CLI_Utility, DuckDB_Utility
#convert results of duckdb query to pandas dataframe
import pandas as pd
# used to pull .env variables into script for login
import os
from dotenv import load_dotenv
# used to track timings of steps in script
import logging as log
import coloredlogs

# create instance of duckdb utility class
duck_db = DuckDB_Utility()
# create instance of sf cli utility class
sf_cli = SF_CLI_Utility()

# Loads variables from .env into the environment
load_dotenv()
# initialize the console logging to aid in time estimate of execution scripts
coloredlogs.install()

#-------------------------------------------------------------------------------
# Step 1. set up connection to mssql.
#-------------------------------------------------------------------------------

# set up env variables as script variables
mssql_server = os.getenv("MSSQL_SERVER")
mssql_database = os.getenv("MSSQL_RCA_DATABASE")
mssql_trusted_connection = os.getenv("MSSQL_TRUSTED_CONNECTION")
mssql_schema = 'dbo'
mssql_table = "SF_CPQ_STG_Accounts"
mssql_alias = "mssql_db"

# set up duck db connection to mssql
connection = duck_db.establish_mssql_duck_db_connection(mssql_server, mssql_database, mssql_trusted_connection, mssql_alias)

#-------------------------------------------------------------------------------
# Step 2. Query migrated accounts from sf org to update
#-------------------------------------------------------------------------------

# set up query of migrated records to export into csv from salesforce
query = "SELECT Id, Account_Number_External_ID__c FROM Account WHERE Migrated_Record__c = true"
# select to query records from
org = "RCA-testing"
# set up filename of where to store Ids for records to be deleted
output_file = "./CSV/OUTPUTS/migrated_accounts_to_update.csv"
# set result format to csv
result_format = "csv"

# generate csv of accounts currently in salesforce
sf_cli.query_salesforce_org(org, query, result_format, output_file = output_file)

#-------------------------------------------------------------------------------
# Step 3. Join sf migrated accounts with mssql db accounts to pull in fields to update
#-------------------------------------------------------------------------------

# query records from staging account table: SF_CPQ_STG_Accounts
# load results into pandas dataframe
log.info(f"[Query account records from database table: {mssql_alias}.{mssql_schema}.{mssql_table}]")
query = f"""
SELECT
    sf_acc.Id,
    mssql_acc.AnnualRevenue
FROM {mssql_alias}.{mssql_schema}.{mssql_table} as mssql_acc
INNER JOIN 'CSV/OUTPUTS/migrated_accounts_to_update.csv' AS sf_acc
ON mssql_acc.Account_Number_External_ID__c = sf_acc.Account_Number_External_ID__c
"""
accounts_to_update_df = duck_db.query_records_from_db(connection, query)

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
# register df so duckdb can see it
duck_db.register_dataframe(connection, accounts_to_update_df, "accounts_to_update_df")

#-------------------------------------------------------------------------------
# Step 5. Upload accounts to update to pre load reporting table
#-------------------------------------------------------------------------------

# set up pre load report table for updating accounts
pre_load_report_update_table_name = "plr_accounts_to_update"

query = f"""
    CREATE OR REPLACE TABLE {mssql_alias}.{mssql_schema}.{pre_load_report_update_table_name} AS
    SELECT * FROM accounts_to_update_df;
"""
duck_db.execute_dml_query(connection, query)

#-------------------------------------------------------------------------------
# Step 6. Upload accounts to sf cli to perform update
#-------------------------------------------------------------------------------

# set up csv filename to be uploaded to salesforce
csv_file_name = "./CSV/INPUTS/upload_accounts_to_update.csv"
# load dataframe into CSV
log.info(f"[Output csv file of account with joined fields for update: {csv_file_name}]")
# remove index column from csv, otherwise will throw an error when attempting to upload to salesforce
accounts_to_update_df.to_csv(csv_file_name, index = False)
# set record type to be updated
record_type = "Account"
# set wait period
wait = "10"
# set dml operation to "update"
dml = "update"
# get job id from insert batch job
job_id = sf_cli.upload_csv_to_sf_cli(org, dml, csv_file_name, record_type, wait)

#-------------------------------------------------------------------------------
# Step 7. retrieve results from update using job_id.
#-------------------------------------------------------------------------------

# get result of job
success_file, failed_file = sf_cli.retrieve_job_results(org, job_id)

#-------------------------------------------------------------------------------
# Step 8. Upload both success and failure results to mssql db.
#-------------------------------------------------------------------------------

# set up new filenames for success and fallout csv
new_success_filename = "./CSV/RESULTS/update_migrated_account_success.csv"
new_fallout_filename = "./CSV/RESULTS/update_migrated_account_fallout.csv"

# check if success file exists, if so move csv to appropriate folder then upload to mssql
if os.path.exists(success_file):
    log.info(f"[Move success csv to new location for job: {job_id}]")
    df_success = pd.read_csv(success_file)
    # remove csv with job id from current directory after placing in new subfolder
    os.remove(success_file)
    # check the file is not empty
    if not df_success.empty:
        df_success.to_csv(new_success_filename, index = False)
        # get success csv file path
        csv_path = "CSV/RESULTS/update_migrated_account_success.csv"
        # set new table name to upload success report to
        result_update_success_table_name = "rus_migrated_accounts"
        table_exists = duck_db.check_if_table_exists(connection, mssql_alias, mssql_schema, result_update_success_table_name)
        if table_exists:
            query = f"""
                INSERT INTO {mssql_alias}.{mssql_schema}.{result_update_success_table_name}
                SELECT src.*
                FROM read_csv('{csv_path}', auto_detect=True) AS src
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM {mssql_alias}.{mssql_schema}.{result_update_success_table_name} AS tgt
                    WHERE tgt.sf__Id = src.sf__Id
                );
            """
            duck_db.execute_dml_query(connection, query)
        if not table_exists:
            query = f"""
                CREATE TABLE {mssql_alias}.{mssql_schema}.{result_update_success_table_name} AS
                SELECT * FROM read_csv('{csv_path}');
            """
            duck_db.execute_dml_query(connection, query)
# check if fallout file exists, if so move csv to appropriate folder then upload to mssql
if os.path.exists(failed_file):
    log.info(f"[Move fallout csv to new location for job: {job_id}]")
    df_fallout = pd.read_csv(failed_file)
    # remove csv with job id from current directory after placing in new subfolder
    os.remove(failed_file)
    # check the file is not empty
    if not df_fallout.empty:
        df_fallout.to_csv(new_fallout_filename, index = False)
        # get success csv file path
        csv_path = "CSV/RESULTS/update_migrated_account_fallout.csv"
        # set new table name to upload fallout report to
        result_update_fallout_table_name = "ruf_migrated_accounts"
        table_exists = duck_db.check_if_table_exists(connection, mssql_alias, mssql_schema, result_update_fallout_table_name)
        if table_exists:
            query = f"""
                INSERT INTO {mssql_alias}.{mssql_schema}.{result_update_fallout_table_name}
                SELECT src.*
                FROM read_csv('{csv_path}', auto_detect=True) AS src
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM {mssql_alias}.{mssql_schema}.{result_update_fallout_table_name} AS tgt
                    WHERE tgt.sf__Id = src.sf__Id
                );
            """
            duck_db.execute_dml_query(connection, query)
        if not table_exists:
            query = f"""
                CREATE TABLE {mssql_alias}.{mssql_schema}.{result_update_fallout_table_name} AS
                SELECT * FROM read_csv('{csv_path}');
            """
            duck_db.execute_dml_query(connection, query)
