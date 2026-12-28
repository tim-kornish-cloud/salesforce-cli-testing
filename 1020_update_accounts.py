"""
Author: Timothy Kornish
Created Date: December 21, 2026
Description:
    Step 1. Set up connection to MSSQL.
    Step 2. Query migrated accounts to update from SF org.
    Step 3. Join SF migrated accounts with MSSQL DB accounts to pull in fields to update.
    Step 4. Add row that should fallout to test failure response.
    Step 5. Upload accounts to update to pre-load reporting table.
    Step 6. Upload accounts via SF CLI to perform update and retrieve results.
    Step 7. Upload both success and failure results to MSSQL DB.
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

# Step 2. Query migrated accounts from SF org to update
org = "RCA-testing"
sf_query = "SELECT Id, Account_Number_External_ID__c FROM Account WHERE Migrated_Record__c = true"
migrated_accounts_file = "CSV/OUTPUTS/migrated_accounts_to_update.csv"
sf_cli.query_salesforce_org(org, sf_query, "csv", output_file=f"./{migrated_accounts_file}")

# Step 3. Join SF migrated accounts with MSSQL DB accounts to pull in fields to update
log.info(f"[Query account records from database table: {duck_db.qualified_table(mssql_alias, mssql_schema, mssql_table)}]")
update_query = f"""
    SELECT
        sf_acc.Id,
        mssql_acc.AnnualRevenue
    FROM {duck_db.qualified_table(mssql_alias, mssql_schema, mssql_table)} AS mssql_acc
    INNER JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_acc
    ON mssql_acc.Account_Number_External_ID__c = sf_acc.Account_Number_External_ID__c
"""
accounts_to_update_df = duck_db.query_records_from_db(connection, update_query)

if accounts_to_update_df.empty:
    log.info(f"[No accounts to update found in sf org: {org}.]")
    log.info("[Exiting script]")
    sys.exit(0)

# Step 4. Add row that should fallout to test failure response
log.info("[Add row to accounts df that will fail update for testing.]")
failing_row = pd.DataFrame([{"Id": "not a sf Id", "AnnualRevenue": "asfd"}])
accounts_to_update_df = pd.concat([accounts_to_update_df, failing_row], ignore_index=True)
duck_db.register_dataframe(connection, accounts_to_update_df, "accounts_to_update_df")

# Step 5. Write CSV and upload pre-load reporting table
duck_db.replace_table_from_csv(
    connection=connection,
    df=accounts_to_update_df,
    csv_path="./CSV/INPUTS/upload_accounts_to_update.csv",
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="plr_1020_accounts_to_update",
)

# Step 6. Upload accounts via SF CLI to perform update and retrieve results
success_df, fallout_df = sf_cli.upload_large_dataset(
    df=accounts_to_update_df,
    org=org,
    dml="update",
    record_type="Account",
    wait_time="10",
    batch_size=10,
    use_multithreading=True,
    cleanup_batches=True,
)

# Step 7. Register & upload results to MSSQL tables
duck_db.register_dataframe(connection, success_df, "success_df")
duck_db.register_dataframe(connection, fallout_df, "fallout_df")

duck_db.write_and_sync_result(
    connection=connection,
    df=success_df,
    csv_path="CSV/RESULTS/update_migrated_account_success.csv",
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="rus_1020_updated_accounts",
    key_columns=["sf__Id"],
)
duck_db.write_and_sync_result(
    connection=connection,
    df=fallout_df,
    csv_path="CSV/RESULTS/update_migrated_account_fallout.csv",
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="ruf_1020_updated_accounts",
    key_columns=["sf__Id"],
)
