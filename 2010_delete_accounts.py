"""
Author: Timothy Kornish
Created Date: December 21, 2026
Description:
             Step 1. Set up connection to mssql.
             Step 2. Query migrated accounts from sf org for deletion.
             Step 3. Add row that should fallout to test failure response
             Step 4. upload accounts to delete to pre load report table
             Step 5. Use sf cli to upload csv data into sf org to delete accounts
             Step 6. Retrieve delete job results using job_id.
             Step 7. Upload both success and failure results to mssql db.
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
# Step 2. Query migrated accounts from sf org for deletion.
#-------------------------------------------------------------------------------

# set up query of migrated records to export into csv from salesforce
query = "SELECT Id, Account_Number_External_ID__c FROM Account WHERE Migrated_Record__c = true"
# select to query records from
org = "RCA-testing"
# set up filename of where to store Ids for records to be deleted
output_file = "./CSV/OUTPUTS/migrated_accounts_to_delete.csv"
# set result format to csv
result_format = "csv"
# set wait time for job to finish
sf_cli.query_salesforce_org(org, query, result_format, output_file = output_file)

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

duck_db.register_dataframe(connection, accounts_to_delete_df, "accounts_to_delete_df")


#-------------------------------------------------------------------------------
# Step 4. upload accounts to delete to pre load report table
#-------------------------------------------------------------------------------

# set new table name for accounts to delete
new_table_name = "plr_2010_accounts_to_delete"

# report accounts to delete to mssql table if csv is not empty
if not accounts_to_delete_df.empty:
    query = f"""
        CREATE OR REPLACE TABLE mssql_db.dbo.{new_table_name} AS
        SELECT * FROM accounts_to_delete_df;
    """
    duck_db.execute_dml_query(connection, query)

# trim down to only Id column then write df to csv
input_file = "./CSV/INPUTS/migrated_accounts_to_delete.csv"
accounts_to_delete_df = accounts_to_delete_df[['Id']]
accounts_to_delete_df.to_csv(input_file, index = False)

#-------------------------------------------------------------------------------
# Step 5. Use sf cli to upload csv data into sf org to delete accounts
#-------------------------------------------------------------------------------

# set sf org to query accounts from
org = "RCA-testing"
# set dml operation to "import", not "insert"
dml = "delete"
# set record type
record_type = "Account"
# set wait period
wait_time = "10"
# batch size set to 7
batch_size = 10
# upload dataset to batch function
success_df, fallout_df = sf_cli.upload_large_dataset(df = accounts_to_delete_df,
                                                     org = org,
                                                     dml = dml,
                                                     record_type = record_type,
                                                     wait_time = wait_time,
                                                     batch_size = batch_size,
                                                     use_multithreading = True,
                                                     cleanup_batches = True)

#-------------------------------------------------------------------------------
#  Step 6. Upload both success and failure results to mssql db.
#-------------------------------------------------------------------------------

# register success and fallout dataframes with duckdb
duck_db.register_dataframe(connection, success_df, "success_df")
duck_db.register_dataframe(connection, fallout_df, "fallout_df")

# set up new filenames for success and fallout csv
new_success_filename = "./CSV/RESULTS/delete_migrated_account_success.csv"
new_fallout_filename = "./CSV/RESULTS/delete_migrated_account_fallout.csv"


# check the file is not empty
if not success_df.empty:
    success_df.to_csv(new_success_filename, index = False)
    # get success csv file path
    csv_path = "CSV/RESULTS/delete_migrated_account_success.csv"
    # set new table name to upload success report to
    result_delete_success_table_name = "rus_2010_deleted_accounts"
    table_exists = duck_db.check_if_table_exists(connection, mssql_alias, mssql_schema, result_delete_success_table_name)
    if table_exists:
        query = f"""
            INSERT INTO {mssql_alias}.{mssql_schema}.{result_delete_success_table_name}
            SELECT src.*
            FROM read_csv('{csv_path}', auto_detect=True) AS src
            WHERE NOT EXISTS (
                SELECT 1
                FROM {mssql_alias}.{mssql_schema}.{result_delete_success_table_name} AS tgt
                WHERE tgt.sf__Id = src.sf__Id
            );
        """
        duck_db.execute_dml_query(connection, query)
    if not table_exists:
        query = f"""
            CREATE TABLE {mssql_alias}.{mssql_schema}.{result_delete_success_table_name} AS
            SELECT * FROM read_csv('{csv_path}');
        """
        duck_db.execute_dml_query(connection, query)


# check the file is not empty
if not fallout_df.empty:
    fallout_df.to_csv(new_fallout_filename, index = False)
    # get success csv file path
    csv_path = "CSV/RESULTS/delete_migrated_account_fallout.csv"
    # set new table name to upload fallout report to
    result_delete_fallout_table_name = "ruf_2010_deleted_accounts"
    table_exists = duck_db.check_if_table_exists(connection, mssql_alias, mssql_schema, result_delete_fallout_table_name)
    if table_exists:
        query = f"""
            INSERT INTO {mssql_alias}.{mssql_schema}.{result_delete_fallout_table_name}
            SELECT src.*
            FROM read_csv('{csv_path}', auto_detect=True) AS src
            WHERE NOT EXISTS (
                SELECT 1
                FROM {mssql_alias}.{mssql_schema}.{result_delete_fallout_table_name} AS tgt
                WHERE tgt.sf__Id = src.sf__Id
            );
        """
        duck_db.execute_dml_query(connection, query)
    if not table_exists:
        query = f"""
            CREATE TABLE {mssql_alias}.{mssql_schema}.{result_delete_fallout_table_name} AS
            SELECT * FROM read_csv('{csv_path}');
        """
        duck_db.execute_dml_query(connection, query)
