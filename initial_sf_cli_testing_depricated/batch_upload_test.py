"""
Author: Timothy Kornish
Created Date: December 18, 2026
Description:
             Step 1. Set up connection to mssql.
             Step 2. Query records from staging table with duckdb
                     and load results into pandas dataframe.
             Step 3. Add row that should fallout to test failure response
             Step 4. upload dataframe into batching function
                     and get back full success/fallout datasets
             Step 5. Upload results to mssql tables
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
# Step 2. query records from staging table with duckdb
#         and load results into pandas dataframe.
#         then load df into csv
#-------------------------------------------------------------------------------

# set up accounts query against mssql
accounts_query = f"""
SELECT
    Name,
    Account_Number_External_ID__c,
    CASE
        WHEN Migrated_Record__c IN ('1', 'true', 'TRUE') THEN TRUE
        WHEN Migrated_Record__c IN ('0', 'false', 'FALSE') THEN FALSE
        ELSE NULL
    END AS Migrated_Record__c
FROM {mssql_alias}.{mssql_schema}.{mssql_table}
ORDER BY Account_Number_External_ID__c
LIMIT 50;
"""

# query records from
accounts_df = duck_db.query_records_from_db(connection, accounts_query)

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
# Step 4. upload dataframe into batching function
#         and get back full success/fallout datasets
#-------------------------------------------------------------------------------


# set sf org to query accounts from
org = "RCA-testing"
# set dml operation to "import", not "insert"
dml = "import"
# set record type
record_type = "Account"
# set wait period
wait_time = "10"
# batch size set to 7
batch_size = 10
# upload dataset to batch function
success_df, fallout_df = sf_cli.upload_large_dataset(df = accounts_df,
                                                     org = org,
                                                     dml = dml,
                                                     record_type = record_type,
                                                     wait_time = wait_time,
                                                     batch_size = batch_size,
                                                     use_multithreading = True)

#-------------------------------------------------------------------------------
# Step 5. Upload results to mssql tables
#-------------------------------------------------------------------------------

# register success and fallout dataframes with duckdb
duck_db.register_dataframe(connection, success_df, "success_df")
duck_db.register_dataframe(connection, fallout_df, "fallout_df")

result_insert_success_table_name = "rus_inserted_accounts"
success_query = f"""
    CREATE OR REPLACE TABLE {mssql_alias}.{mssql_schema}.{result_insert_success_table_name} AS
    SELECT * FROM success_df;
"""
duck_db.execute_dml_query(connection, success_query)

result_insert_fallout_table_name = "ruf_inserted_accounts"
fallout_query = f"""
    CREATE OR REPLACE TABLE {mssql_alias}.{mssql_schema}.{result_insert_fallout_table_name} AS
    SELECT * FROM fallout_df;
"""

duck_db.execute_dml_query(connection, fallout_query)
