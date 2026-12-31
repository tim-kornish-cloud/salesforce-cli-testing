"""
Author: Timothy Kornish
Created Date: December 29, 2026
Description:
             Step 1. Set up connection to mssql.
             Step 2. Query records from staging table with duckdb
                     and load results into pandas dataframe.
             Step 3. Add row that should fallout to test failure response
             Step 4. Query orders in saleforce
             Step 5. Find already loaded orders, upload report to mssql
             Step 6. Find delta net new orders
             Step 7. Query accounts in Salesforce
             Step 8. Determine which new orders don't have a related account
                     migrated into salesforce, report orders without related account to mssql db
             Step 9. process orders with a related migrated account into salesforce
                     using sf cli to upload order data into sf org and retrieve results.
             Step 10. Upload results to mssql tables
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
import sys
import json

# create instance of duckdb utility class
duck_db = DuckDB_Utility()
# create instance of sf cli utility class
sf_cli = SF_CLI_Utility()

# Loads variables from .env into the environment
load_dotenv()
# initialize the console logging to aid in time estimate of execution scripts
coloredlogs.install()

# Step 1. set up connection to mssql.
# set up env variables as script variables
mssql_server = os.getenv("MSSQL_SERVER")
mssql_database = os.getenv("MSSQL_RCA_DATABASE")
mssql_trusted_connection = os.getenv("MSSQL_TRUSTED_CONNECTION")
mssql_schema = 'dbo'
mssql_table = "SF_CPQ_STG_SBQQ__Order__c"
mssql_alias = "mssql_db"

# set up duck db connection to mssql
connection = duck_db.establish_mssql_duck_db_connection(mssql_server, mssql_database, mssql_trusted_connection, mssql_alias)

# Step 2. Query staging table via DuckDB
order_query = f"""
SELECT
CAST(scsq.Quote_External_ID__c AS VARCHAR(255)) AS Order_External_ID__c
FROM mssql_db.dbo.SF_CPQ_STG_Order as scso
INNER JOIN mssql_db.dbo.SF_CPQ_STG_SBQQ__Quote__c as scsq
	ON CAST(scso.SBQQ__Quote__c AS VARCHAR(100)) = CAST(scsq.Id AS VARCHAR(100))"""
order_df = duck_db.query_records_from_db(connection, order_query)

if order_df.empty:
    log.info(f"[No order to insert found in: {mssql_database}.{mssql_table}]")
    log.info("[Exiting script]")
    sys.exit(0)

# Step 3. Add rows that should fallout to test failure response
log.info("[Add row to order df that will fail insert for testing.]")
failing_row = pd.DataFrame([{"Order_External_ID__c" : "asdf"}])
order_df = pd.concat([order_df, failing_row], ignore_index=True)
duck_db.register_dataframe(connection, order_df, "order_df")

# Step 4. Query order in Salesforce
org = "RCA-testing"
sf_query = """SELECT
                Id,
                Order_External_ID__c
              FROM Order
              WHERE Order_External_ID__c != NULL
              AND Account.Account_Number_External_ID__c != NULL"""
loaded_order_file = "CSV/OUTPUTS/order_in_salesforce.csv"
sf_cli.query_salesforce_org(org, sf_query, "csv", output_file=f"./{loaded_order_file}")

# Step 5. Find already loaded order, upload report to mssql
log.info(f"[Check any records with external id already exist sf org: {org}]")
has_loaded_records = os.path.exists(loaded_order_file) and os.path.getsize(loaded_order_file) > 2

if has_loaded_records:
    print('loaded order')
    loaded_order_query = f"""
        SELECT sf_order.*
        FROM order_df
        INNER JOIN '{loaded_order_file}' AS sf_order
        ON order_df.Order_External_ID__c = sf_order.Order_External_ID__c
    """
    order_already_loaded_df = duck_db.query_records_from_db(connection, loaded_order_query)

    duck_db.sync_csv_to_mssql(
        connection=connection,
        csv_path=loaded_order_file,
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="plr_1070_app_usage_assignment_already_loaded",
        key_columns=["Order_External_ID__c"],
        truncate_if_empty=True,
        is_empty=order_already_loaded_df.empty,
    )

# Step 6. Query migrated AppUsageAssignment records in Salesforce
sf_query = """SELECT
	Id,
	Name,
	TYPEOF Record WHEN Order THEN Id, Order_External_ID__c ELSE Id END,
	RecordId
FROM AppUsageAssignment
WHERE Record.Id != NULL"""
migrated_app_usage_assignment_file = "CSV/OUTPUTS/migrated_app_usage_assignment_in_salesforce.csv"
sf_cli.query_salesforce_org(org, sf_query, "csv", output_file=f"./{migrated_app_usage_assignment_file}")

def parse_sobject(val):
    if isinstance(val, dict):
        return val
    if pd.isna(val) or not str(val).strip():
        return {}
    return json.loads(val)


df = pd.read_csv(migrated_app_usage_assignment_file)
parsed = df["Record"].apply(parse_sobject)
normalized = pd.json_normalize(parsed)
df = pd.concat([df.drop(columns=["Record"]), normalized], axis=1)
df = df[df['Order_External_ID__c'].notna()]
print(df.head())
sys.exit()

# Step 7. Determine which new order don't have a related account
#         migrated into salesforce, report order without related account to mssql db
log.info(f"[Check any records with external id already exist sf org: {org}]")
has_loaded_records = os.path.exists(migrated_accounts_file) and os.path.getsize(migrated_accounts_file) > 2

if has_loaded_records:
    print('order without migrated accounts')
    order_without_accounts_query = f"""
        SELECT order_df.*
        FROM order_df
        ANTI JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_app_usage_assignment
        ON order_df.Order_External_ID__c = sf_app_usage_assignment.Order_External_ID__c
    """
    order_without_migrated_accounts_df = duck_db.query_records_from_db(connection, order_without_accounts_query)
else:
    print("no order has a migrated account")
    order_without_migrated_accounts_df = order_df

order_without_migrated_accounts_file = "CSV/OUTPUTS/order_without_migrated_accounts_in_salesforce.csv"
order_without_migrated_accounts_df.to_csv(order_without_migrated_accounts_file, index = False)

duck_db.sync_csv_to_mssql(
    connection=connection,
    csv_path=order_without_migrated_accounts_file,
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="plr_1070_order_without_migrated_app_usage_assignment",
    key_columns=["Order_External_ID__c"],
    truncate_if_empty=True,
    is_empty=order_without_migrated_accounts_df.empty,
)

# Step 8. Find delta net new order
log.info("[Isolate delta of new order to be inserted]")
has_loaded_records = os.path.exists(loaded_order_file) and os.path.getsize(loaded_order_file) > 2
if has_loaded_records:
    delta_query = f"""
        SELECT
        sf_accounts.Id AS QuoteAccountId,
        order_df.Migrated_Record__c,
        order_df.Order_External_ID__c,
        order_df.Name,
        order_df.StartDate,
        order_df.Status,
        order_df.Quote_Lines__c
        FROM order_df
        INNER JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_accounts
        ON order_df.Account_Number_External_ID__c = sf_accounts.Account_Number_External_ID__c
        ANTI JOIN read_csv('{loaded_order_file}', auto_detect=True) AS order_without_accounts
        ON order_df.Order_External_ID__c = order_without_accounts.Order_External_ID__c
    """
else:
    delta_query = f"""
        SELECT
        sf_accounts.Id AS QuoteAccountId,
        order_df.Migrated_Record__c,
        order_df.Order_External_ID__c,
        order_df.Name,
        order_df.StartDate,
        order_df.Status,
        order_df.Quote_Lines__c
        FROM order_df
        INNER JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_accounts
        ON order_df.Account_Number_External_ID__c = sf_accounts.Account_Number_External_ID__c
    """

order_to_insert_df = duck_db.query_records_from_db(connection, delta_query)
order_to_insert_file = "CSV/INPUTS/order_to_insert.csv"
order_to_insert_df.to_csv(order_to_insert_file, index = False)

# Step 9. Write delta CSV and upload pre-load table
duck_db.replace_table_from_csv(
    connection=connection,
    df=order_to_insert_df,
    csv_path="./CSV/INPUTS/order_to_insert.csv",
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="plr_1070_app_usage_assignment_to_insert",
)
if not order_to_insert_df.empty:
    # Step 10. Upload order via SF CLI
    success_df, fallout_df = sf_cli.upload_large_dataset(
        df=order_to_insert_df,
        org=org,
        dml="import",
        record_type="AppUsageAssignment",
        wait_time="10",
        batch_size=25,
        use_multithreading=True,
        max_workers=5,
        cleanup_batches=True,
    )
    # Step 11. Upload results to mssql tables
    duck_db.write_and_sync_result(
        connection=connection,
        df=success_df,
        csv_path="CSV/RESULTS/insert_migrated_app_usage_assignment_success.csv",
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="rus_1070_inserted_app_usage_assignment",
        key_columns=["Order_External_ID__c"],
    )
    duck_db.write_and_sync_result(
        connection=connection,
        df=fallout_df,
        csv_path="CSV/RESULTS/insert_migrated_app_usage_assignment_fallout.csv",
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="ruf_1070_inserted_app_usage_assignment",
        key_columns=["Order_External_ID__c"],
    )
