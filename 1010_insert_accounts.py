"""
Author: Timothy Kornish
Created Date: December 18, 2026
Description:
    Step 1. Set up connection to mssql.
    Step 2. Query records from staging table with duckdb and load into pandas df.
    Step 3. Add row that should fallout to test failure response.
    Step 4. Query accounts in salesforce.
    Step 5. Find already loaded accounts, upload report to mssql.
    Step 6. Find delta net new accounts.
    Step 7. Process results from df to CSV and upload to mssql table.
    Step 8. Use sf cli to upload account data into sf org and retrieve results.
    Step 9. Upload results to mssql tables.
"""

from collections.abc import Sequence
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

# Step 2. Query staging table via DuckDB
accounts_query = f"""
    SELECT
        Name,
        Account_Number_External_ID__c,
        CASE
            WHEN Migrated_Record__c IN ('1', 'true', 'TRUE') THEN TRUE
            WHEN Migrated_Record__c IN ('0', 'false', 'FALSE') THEN FALSE
            ELSE NULL
        END AS Migrated_Record__c
    FROM {duck_db.qualified_table(mssql_alias, mssql_schema, mssql_table)}
    ORDER BY Account_Number_External_ID__c
    LIMIT 30;
"""
accounts_df = duck_db.query_records_from_db(connection, accounts_query)

if accounts_df.empty:
    log.info(f"[No accounts to insert found in: {mssql_database}.{mssql_table}]")
    log.info("[Exiting script]")
    sys.exit(0)

# Step 3. Add failing test row
log.info("[Add row to accounts df that will fail insert for testing.]")
failing_row = pd.DataFrame(
    [{"Name": "failing row account", "Account_Number_External_ID__c": "1", "Migrated_Record__c": "asdf"}]
)
accounts_df = pd.concat([accounts_df, failing_row], ignore_index=True)
duck_db.register_dataframe(connection, accounts_df, "accounts_df")

# Step 4. Query accounts in Salesforce
org = "RCA-testing"
sf_query = "SELECT Id, Account_Number_External_ID__c FROM Account WHERE Account_Number_External_ID__c != null"
loaded_accounts_file = "CSV/OUTPUTS/accounts_in_salesforce.csv"
sf_cli.query_salesforce_org(org, sf_query, "csv", output_file=f"./{loaded_accounts_file}")

# Step 5. Find already-loaded accounts & sync report to MSSQL
log.info(f"[Check any records with external id already exist sf org: {org}]")
has_loaded_records = os.path.exists(loaded_accounts_file) and os.path.getsize(loaded_accounts_file) > 2

if has_loaded_records:
    loaded_accounts_query = f"""
        SELECT sf_accounts.*
        FROM accounts_df
        INNER JOIN '{loaded_accounts_file}' AS sf_accounts
        ON accounts_df.Account_Number_External_ID__c = sf_accounts.Account_Number_External_ID__c
    """
    accounts_already_loaded_df = duck_db.query_records_from_db(connection, loaded_accounts_query)
else:
    accounts_already_loaded_df = pd.DataFrame()

duck_db.sync_csv_to_mssql(
    connection=connection,
    csv_path=loaded_accounts_file,
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="plr_1010_accounts_already_loaded",
    key_columns=["Account_Number_External_ID__c"],
    truncate_if_empty=True,
    is_empty=accounts_already_loaded_df.empty,
)

# Step 6. Find delta net-new accounts
log.info("[Isolate delta of new Accounts to be inserted]")
if accounts_already_loaded_df.empty:
    accounts_to_insert_df = accounts_df
else:
    delta_query = f"""
        SELECT accounts_df.*
        FROM accounts_df
        ANTI JOIN read_csv('{loaded_accounts_file}', auto_detect=True) AS sf_acc
        ON accounts_df.Account_Number_External_ID__c = sf_acc.Account_Number_External_ID__c
    """
    accounts_to_insert_df = duck_db.query_records_from_db(connection, delta_query)

# Step 7. Write delta CSV and upload pre-load table
duck_db.replace_table_from_csv(
    connection=connection,
    df=accounts_to_insert_df,
    csv_path="./CSV/INPUTS/accounts_to_insert.csv",
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="plr_1010_accounts_to_insert",
)

if not accounts_to_insert_df.empty:
    # Step 8. Upload accounts via SF CLI
    success_df, fallout_df = sf_cli.upload_large_dataset(
        df=accounts_to_insert_df,
        org=org,
        dml="import",
        record_type="Account",
        wait_time="10",
        batch_size=10,
        use_multithreading=True,
        max_workers=5,
        cleanup_batches=True,
    )

    # Step 9. Register & upload results to MSSQL
    duck_db.register_dataframe(connection, success_df, "success_df")
    duck_db.register_dataframe(connection, fallout_df, "fallout_df")

    duck_db.write_and_sync_result(
        connection=connection,
        df=success_df,
        csv_path="CSV/RESULTS/insert_migrated_account_success.csv",
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="rus_1010_inserted_accounts",
        key_columns=["Account_Number_External_ID__c"],
    )
    duck_db.write_and_sync_result(
        connection=connection,
        df=fallout_df,
        csv_path="CSV/RESULTS/insert_migrated_account_fallout.csv",
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="ruf_1010_inserted_accounts",
        key_columns=["Account_Number_External_ID__c"],
    )
