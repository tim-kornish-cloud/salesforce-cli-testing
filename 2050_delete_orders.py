"""
Author: Timothy Kornish
Created Date: December 29, 2026
Description:
    Step 1. Set up connection to MSSQL.
    Step 2. Query migrated order from SF org for deletion.
    Step 3. Add row that should fallout to test failure response.
    Step 4. Upload order to delete to pre-load reporting table and input CSV.
    Step 5. Upload order via SF CLI to delete records and retrieve results.
    Step 6. Upload both success and failure results to MSSQL DB.
"""

import logging as log
import os
import sys

import coloredlogs
import pandas as pd
from dotenv import load_dotenv

from duckdb_sf_cli_utilities import DuckDB_Utility, SF_CLI_Utility

load_dotenv()
coloredlogs.install()

duck_db = DuckDB_Utility()
sf_cli = SF_CLI_Utility()

# Step 1. Set up connection to MSSQL
mssql_server = os.getenv("MSSQL_SERVER")
mssql_database = os.getenv("MSSQL_RCA_DATABASE")
mssql_trusted_connection = os.getenv("MSSQL_TRUSTED_CONNECTION")
mssql_schema = "dbo"
mssql_table = "SF_CPQ_STG_Accounts"
mssql_alias = "mssql_db"

connection = duck_db.establish_mssql_duck_db_connection(
    mssql_server, mssql_database, mssql_trusted_connection, mssql_alias
)

# Step 2. Query migrated order from SF org for deletion
org = "RCA-testing"
sf_query = """SELECT Id, Account.Account_Number_External_ID__c, Order_External_ID__c
              FROM Order
              WHERE Order_External_ID__c != NULL
              AND Account.Account_Number_External_ID__c != NULL"""
deleted_order_file = "CSV/OUTPUTS/migrated_order_to_delete.csv"
sf_cli.query_salesforce_org(org, sf_query, "csv", output_file=f"./{deleted_order_file}")

has_records_to_delete = (
    os.path.exists(deleted_order_file) and os.path.getsize(deleted_order_file) > 2
)
order_to_delete_df = pd.read_csv(deleted_order_file) if has_records_to_delete else pd.DataFrame()

if order_to_delete_df.empty:
    log.info("[No accounts to delete found, exiting script]")
    sys.exit(0)

# Step 3. Add row that should fallout to test failure response
log.info("[Add row to accounts df that will fail delete for testing.]")
failing_row = pd.DataFrame(
    [{"Id": "failing account Id",
      "Account.Account_Number_External_ID__c": "asdf",
      "Order_External_ID__c" : "asdf"}]
)
order_to_delete_df = pd.concat([order_to_delete_df, failing_row], ignore_index=True)
duck_db.register_dataframe(connection, order_to_delete_df, "order_to_delete_df")

# Step 4. Write pre-load reporting table and trim to Id-only input CSV
duck_db.replace_table_from_csv(
    connection=connection,
    df=order_to_delete_df,
    csv_path="./CSV/INPUTS/plr_2020_order_to_delete.csv",
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="plr_2050_order_to_delete",
)

order_to_delete_ids_df = order_to_delete_df[["Id"]]
input_file = "./CSV/INPUTS/migrated_order_to_delete.csv"
log.info(f"[Output csv file of order Ids for delete: {input_file}]")
order_to_delete_ids_df.to_csv(input_file, index=False)

# Step 5. Upload orders via SF CLI to delete records and retrieve results
success_df, fallout_df = sf_cli.upload_large_dataset(
    df=order_to_delete_ids_df,
    org=org,
    dml="delete",
    record_type="Order",
    wait_time="10",
    batch_size=10,
    use_multithreading=True,
    cleanup_batches=True,
)

# Step 6. Register & upload results to MSSQL tables
duck_db.register_dataframe(connection, success_df, "success_df")
duck_db.register_dataframe(connection, fallout_df, "fallout_df")

duck_db.write_and_sync_result(
    connection=connection,
    df=success_df,
    csv_path="CSV/RESULTS/delete_migrated_order_success.csv",
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="rus_2050_deleted_order",
    key_columns=["sf__Id"],
)
duck_db.write_and_sync_result(
    connection=connection,
    df=fallout_df,
    csv_path="CSV/RESULTS/delete_migrated_order_fallout.csv",
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="ruf_2050_deleted_order",
    key_columns=["sf__Id"],
)
