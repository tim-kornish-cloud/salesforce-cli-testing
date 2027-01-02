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
app_usage_assignment_df = pd.read_csv(migrated_app_usage_assignment_file)

app_usage_assignment_df = duck_db.parse_sobject_with_record_id(df = app_usage_assignment_df,
                                     column = "Record",
                                     prefix = "Order__",
                                     columns_rename = {"attributes.type" : "Type"},
                                     drop_attributes = True)
app_usage_assignment_df.dropna(subset=["Order__Order_External_ID__c"], inplace=True)
print(app_usage_assignment_df.head())
print(order_df.head())
duck_db.register_dataframe(connection, app_usage_assignment_df, "app_usage_assignment_df")

# Step 7. Find already loaded order, upload report to mssql
log.info(f"[Check any records with external id already exist sf org: {org}]")

if not app_usage_assignment_df.empty:
    print('loaded order')
    loaded_app_usage_assignment_query = f"""
        SELECT
            app_usage_assignment_df.Id,
            app_usage_assignment_df.Name,
            app_usage_assignment_df.RecordId,
            order_df.Order_External_ID__c
        FROM order_df
        INNER JOIN app_usage_assignment_df
        ON CAST(order_df.Order_External_ID__c AS VARCHAR) = CAST(app_usage_assignment_df.Order__Order_External_ID__c AS VARCHAR)
    """
    app_usage_assignment_already_loaded_df = duck_db.query_records_from_db(connection, loaded_app_usage_assignment_query)

    duck_db.sync_csv_to_mssql(
        connection=connection,
        csv_path=loaded_order_file,
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="plr_1070_app_usage_assignment_already_loaded",
        key_columns=["Order_External_ID__c"],
        truncate_if_empty=True,
        is_empty=app_usage_assignment_already_loaded_df.empty,
    )


# Step 8. Find delta net new order
log.info("[Isolate delta of new order to be inserted]")
has_loaded_records = os.path.exists(loaded_order_file) and os.path.getsize(loaded_order_file) > 2
if has_loaded_records:
    delta_query = f"""
        SELECT
        sf_order.Id AS RecordId,
        'RevenueLifecycleManagement' AS AppUsageType
        FROM read_csv('{loaded_order_file}', auto_detect=True) AS sf_order
        ANTI JOIN app_usage_assignment_df
        ON sf_order.Order_External_ID__c = app_usage_assignment_df.Order__Order_External_ID__c
    """
else:
    log.info("[No loaded orders to add App Usage Assignments for.]")
    sys.exit()

order_to_insert_df = duck_db.query_records_from_db(connection, delta_query)
print(order_to_insert_df.head())
order_to_insert_file = "CSV/INPUTS/order_to_insert.csv"

# Step 8.5. Add rows that should fallout to test failure response
log.info("[Add row to order df that will fail insert for testing.]")
failing_row = pd.DataFrame([{"RecordId" : "invalid record Id",
                             "AppUsageType" : "RevenueLifecycleManagement"}])
order_to_insert_df = pd.concat([order_to_insert_df, failing_row], ignore_index=True)
duck_db.register_dataframe(connection, order_to_insert_df, "order_to_insert_df")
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
        key_columns=["sf__Id"],
    )
    duck_db.write_and_sync_result(
        connection=connection,
        df=fallout_df,
        csv_path="CSV/RESULTS/insert_migrated_app_usage_assignment_fallout.csv",
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="ruf_1070_inserted_app_usage_assignment",
        key_columns=["sf__Id"],
    )
