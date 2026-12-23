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
             Step 6. Find delta net new accounts
             Step 7. Process results from df to CSV and upload to mssql table
             Step 8. Use sf cli to upload csv data into sf org.
             Step 9. Retrieve results using job_id.
             Step 10. Upload both success and failure results to mssql db.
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
LIMIT 20;
"""

# query records from
accounts_df = duck_db.query_records_from_db(connection, accounts_query)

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
# register df with duck db
duck_db.register_dataframe(connection, accounts_df, "accounts_df")


#-------------------------------------------------------------------------------
# Step 4. query accounts in saleforce
#-------------------------------------------------------------------------------

# set sf org to query accounts from
org = "RCA-testing"
# set query of accounts with field to perform join on
query = "SELECT Id, Account_Number_External_ID__c FROM Account WHERE Account_Number_External_ID__c != null"
# set output file for accounts currently in salesforce org
accounts_output_file = "./CSV/OUTPUTS/accounts_in_salesforce.csv"
# set result format to csv
result_format = "csv"

# generate csv of accounts currently in salesforce
sf_cli.query_salesforce_org(org, query, result_format, output_file = accounts_output_file)

#-------------------------------------------------------------------------------
# Step 5. find already loaded accounts, upload report to mssql
#-------------------------------------------------------------------------------

# loaded accounts csv
loaded_accounts_file = "CSV/OUTPUTS/accounts_in_salesforce.csv"
# accounts in salesforce file path
loaded_accounts_file_path = f"./{loaded_accounts_file}"

log.info(f"[Check any records with external id already exist sf org: {org}]")
# check if csv size longer than 2 for the line break
# this means a blank csv file
if not os.path.getsize(loaded_accounts_file_path) > 2:
    # create empty data frame to represent empty csv
    accounts_already_loaded_df = pd.DataFrame()
# the csv file is not empty
if os.path.getsize(loaded_accounts_file_path) > 2:
    # create query:
    loaded_accounts_query = f"""
    SELECT
        sf_acc.*
    FROM accounts_df
    INNER JOIN '{loaded_accounts_file}' AS sf_acc
    ON accounts_df.Account_Number_External_ID__c = sf_acc.Account_Number_External_ID__c
    """
    # load accounts that are already in salesforce into a dataframe
    accounts_already_loaded_df = duck_db.query_records_from_db(connection, loaded_accounts_query)

# set report table name for accounts already loaded
pre_load_report_table_name = "plr_accounts_already_loaded"

table_exists = duck_db.check_if_table_exists(connection, mssql_alias, mssql_schema, pre_load_report_table_name)

# check if reporting table exists, then upload records already in SF if there are any.
if table_exists:
    # truncate table if df is empty, purge previous run results
    if accounts_already_loaded_df.empty:
        duck_db.truncate_table_in_db(connection, mssql_alias, mssql_schema, pre_load_report_table_name)
    # if accounts are already loaded, add to reporting table
    if not accounts_already_loaded_df.empty:
        # insert delta net new records into table
        query = f"""
        INSERT INTO {mssql_alias}.{mssql_schema}.{pre_load_report_table_name}
        SELECT src.*
        FROM read_csv('{loaded_accounts_file}', auto_detect=True) AS src
        WHERE NOT EXISTS (
            SELECT 1
            FROM {mssql_alias}.{mssql_schema}.{pre_load_report_table_name} AS tgt
            WHERE tgt.Account_Number_External_ID__c = src.Account_Number_External_ID__c
        );
        """
        duck_db.execute_dml_query(connection, query)
if not table_exists:
    if accounts_already_loaded_df.empty:
        # do nothing, table doesn't exist and no records to upload
        log.info(f"[No accounts to load to: {pre_load_report_table_name}]")
    if not accounts_already_loaded_df.empty:
        # no table exists, but records to upload, create new table
        query = f"""
            CREATE TABLE {mssql_alias}.{mssql_schema}.{pre_load_report_table_name} AS
            SELECT * FROM read_csv('{loaded_accounts_file}');
        """
        duck_db.execute_dml_query(connection, query)

#-------------------------------------------------------------------------------
# Step 6. Find delta net new accounts
#-------------------------------------------------------------------------------

# find delta of new accounts to upload into salesforce
log.info(f"[Isolate delta of new Accounts to be inserted]")
if accounts_already_loaded_df.empty:
    # load all records in accounts_df
    accounts_to_insert_df = accounts_df
if not accounts_already_loaded_df.empty:
    query = f"""
    SELECT
        accounts_df.*
    FROM accounts_df
    ANTI JOIN read_csv('{loaded_accounts_file}', auto_detect=True) AS sf_acc
    ON accounts_df.Account_Number_External_ID__c = sf_acc.Account_Number_External_ID__c
    """
    accounts_to_insert_df = duck_db.query_records_from_db(connection, query)

#-------------------------------------------------------------------------------
# Step 7. process results from df to CSV and upload to mssql table
#-------------------------------------------------------------------------------

pre_load_report_table_name = "plr_accounts_to_insert"

# set up csv filename to be uploaded to salesforce
csv_file_name = "./CSV/INPUTS/accounts_to_insert.csv"
# load dataframe into CSV
log.info(f"[Output query results to : {csv_file_name}]")
# remove index column from csv, otherwise will throw an error when attempting to upload to salesforce
accounts_to_insert_df.to_csv(csv_file_name, index = False)

# truncate table if df is empty, purge previous run results
if accounts_to_insert_df.empty:
    duck_db.truncate_table_in_db(connection, mssql_alias, mssql_schema, pre_load_report_table_name)
# if there are accounts to insert, upload to reporting table before inserting into sf
if not accounts_to_insert_df.empty:
    query = f"""
        CREATE OR REPLACE TABLE {mssql_alias}.{mssql_schema}.{pre_load_report_table_name} AS
        SELECT * FROM read_csv('{csv_file_name}');
    """
    duck_db.execute_dml_query(connection, query)

#-------------------------------------------------------------------------------
# Step 8. use sf cli to upload csv data into sf org.
#-------------------------------------------------------------------------------

# set record type of csv file to upload records into salesforce
record_type = "Account"
# set wait period
wait = "10"
# set dml operation to "import", not "insert"
dml = "import"
# get job id from insert batch job
job_id = sf_cli.upload_csv_to_sf_cli(org, dml, csv_file_name, record_type, wait)

#-------------------------------------------------------------------------------
# Step 9. retrieve results using job_id.
#-------------------------------------------------------------------------------

# get result of job
success_file, failed_file = sf_cli.retrieve_job_results(org, job_id)

#-------------------------------------------------------------------------------
# Step 10. Upload both success and failure results to mssql db.
#-------------------------------------------------------------------------------

# set up new filenames for success and fallout csv
new_success_filename = "./CSV/RESULTS/insert_migrated_account_success.csv"
new_fallout_filename = "./CSV/RESULTS/insert_migrated_account_fallout.csv"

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
        csv_path = "CSV/RESULTS/insert_migrated_account_success.csv"
        # set new table name to upload success report to
        result_insert_success_table_name = "rus_inserted_accounts"
        table_exists = duck_db.check_if_table_exists(connection, mssql_alias, mssql_schema, result_insert_success_table_name)
        if table_exists:
            query = f"""
                INSERT INTO {mssql_alias}.{mssql_schema}.{result_insert_success_table_name}
                SELECT src.*
                FROM read_csv('{csv_path}', auto_detect=True) AS src
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM {mssql_alias}.{mssql_schema}.{result_insert_success_table_name} AS tgt
                    WHERE tgt.Account_Number_External_ID__c = src.Account_Number_External_ID__c
                );
            """
            duck_db.execute_dml_query(connection, query)
        if not table_exists:
            query = f"""
                CREATE TABLE {mssql_alias}.{mssql_schema}.{result_insert_success_table_name} AS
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
        csv_path = "CSV/RESULTS/insert_migrated_account_fallout.csv"
        # set new table name to upload fallout report to
        result_insert_fallout_table_name = "ruf_inserted_accounts"
        table_exists = duck_db.check_if_table_exists(connection, mssql_alias, mssql_schema, result_insert_fallout_table_name)
        if table_exists:
            query = f"""
                INSERT INTO {mssql_alias}.{mssql_schema}.{result_insert_fallout_table_name}
                SELECT src.*
                FROM read_csv('{csv_path}', auto_detect=True) AS src
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM {mssql_alias}.{mssql_schema}.{result_insert_fallout_table_name} AS tgt
                    WHERE tgt.Account_Number_External_ID__c = src.Account_Number_External_ID__c
                );
            """
            duck_db.execute_dml_query(connection, query)
        if not table_exists:
            query = f"""
                CREATE TABLE {mssql_alias}.{mssql_schema}.{result_insert_fallout_table_name} AS
                SELECT * FROM read_csv('{csv_path}');
            """
            duck_db.execute_dml_query(connection, query)
