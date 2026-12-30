"""
Author: Timothy Kornish
Created Date: December 29, 2026
Description:
             Step 1. Set up connection to mssql.
             Step 2. Query records from staging table with duckdb
                     and load results into pandas dataframe.
             Step 3. Add row that should fallout to test failure response
             Step 4. Query quotes in saleforce
             Step 5. Find already loaded quotes, upload report to mssql
             Step 6. Find delta net new quotes
             Step 7. Query accounts in Salesforce
             Step 8. Determine which new quotes don't have a related account
                     migrated into salesforce, report quotes without related account to mssql db
             Step 9. process quotes with a related migrated account into salesforce
                     using sf cli to upload quote data into sf org and retrieve results.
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
mssql_table = "SF_CPQ_STG_SBQQ__Quote__c"
mssql_alias = "mssql_db"

# set up duck db connection to mssql
connection = duck_db.establish_mssql_duck_db_connection(mssql_server, mssql_database, mssql_trusted_connection, mssql_alias)

# Step 2. Query staging table via DuckDB
quote_query = f"""
WITH quote_lines AS (
    SELECT
        CAST(scsql.SBQQ__Quote__c AS VARCHAR(100)) AS quote_id,
        STRING_AGG(CAST(CAST(prod.Name AS VARCHAR(4000)) AS VARCHAR(4000)), ' | 'ORDER BY CAST(prod.Name AS VARCHAR(4000))) AS quote_line_concat
    FROM mssql_db.dbo.SF_CPQ_STG_SBQQ__QuoteLine__c scsql
    INNER JOIN mssql_db.dbo.SF_CPQ_STG_Product2 prod
        ON CAST(prod.Id AS VARCHAR(100)) = CAST(scsql.SBQQ__Product__c AS VARCHAR(100))
    GROUP BY CAST(scsql.SBQQ__Quote__c AS VARCHAR(100))
)
SELECT
    CAST(scsa.Account_Number_External_ID__c AS VARCHAR(255)) AS Account_Number_External_ID__c,
    CAST(scsq.Migrated_Record__c AS VARCHAR(255)) AS Migrated_Record__c,
    CAST(scsq.Quote_External_ID__c AS VARCHAR(255)) AS Quote_External_ID__c,
    CAST(scsq.Quote_External_ID__c AS VARCHAR(255)) AS Name,
    scsq.SBQQ__StartDate__c AS StartDate,
    CAST(scsq.SBQQ__Status__c AS VARCHAR(255)) AS Status,
    quote_lines.quote_line_concat AS Quote_Lines__c
FROM mssql_db.dbo.SF_CPQ_STG_SBQQ__Quote__c scsq
INNER JOIN mssql_db.dbo.SF_CPQ_STG_Accounts scsa
    ON CAST(scsq.SBQQ__Account__c AS VARCHAR(100)) = CAST(scsa.Id AS VARCHAR(100))
INNER JOIN quote_lines
    ON CAST(scsq.Id AS VARCHAR(100)) = quote_lines.quote_id
ORDER BY
    CAST(scsa.Account_Number_External_ID__c AS VARCHAR(255)),
    CAST(scsq.Quote_External_ID__c AS VARCHAR(255));"""
quote_df = duck_db.query_records_from_db(connection, quote_query)

if quote_df.empty:
    log.info(f"[No contacts to insert found in: {mssql_database}.{mssql_table}]")
    log.info("[Exiting script]")
    sys.exit(0)

# Step 3. Add rows that should fallout to test failure response
log.info("[Add row to contacts df that will fail insert for testing.]")
failing_row = pd.DataFrame(
    [{"Account_Number_External_ID__c" : "1",
      "Status" : "Negotiation/Review",
      "Quote_External_ID__c": "failing quote",
      "Migrated_Record__c": "asdf"},
      {"Account_Number_External_ID__c" : "00c6e0fe-1a46-467a-9106-a1f7fe7fcacf",
      "Status" : "Negotiation/Review",
      "Quote_External_ID__c": "failing quote",
      "Migrated_Record__c": "asdf"}]
)
quote_df = pd.concat([quote_df, failing_row], ignore_index=True)
duck_db.register_dataframe(connection, quote_df, "quote_df")

# Step 4. Query contacts in Salesforce
org = "RCA-testing"
sf_query = """SELECT
                Id,
                Name,
                Quote_External_ID__c,
                QuoteAccount.Account_Number_External_ID__c,
                StartDate,
                Status,
                Quote_Lines__c
              FROM Quote
              WHERE Quote_External_ID__c != NULL
              AND QuoteAccount.Account_Number_External_ID__c != NULL"""
loaded_quote_file = "CSV/OUTPUTS/quote_in_salesforce.csv"
sf_cli.query_salesforce_org(org, sf_query, "csv", output_file=f"./{loaded_quote_file}")

# Step 5. Find already loaded quote, upload report to mssql
log.info(f"[Check any records with external id already exist sf org: {org}]")
has_loaded_records = os.path.exists(loaded_quote_file) and os.path.getsize(loaded_quote_file) > 2

if has_loaded_records:
    print('loaded quote')
    loaded_quote_query = f"""
        SELECT sf_quote.*
        FROM quote_df
        INNER JOIN '{loaded_quote_file}' AS sf_quote
        ON quote_df.Quote_External_ID__c = sf_quote.Quote_External_ID__c
    """
    quote_already_loaded_df = duck_db.query_records_from_db(connection, loaded_quote_query)

    duck_db.sync_csv_to_mssql(
        connection=connection,
        csv_path=loaded_quote_file,
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="plr_1050_quote_already_loaded",
        key_columns=["Quote_External_ID__c"],
        truncate_if_empty=True,
        is_empty=quote_already_loaded_df.empty,
    )

# Step 6. Query migrated accounts in Salesforce
sf_query = "SELECT Id, Account_Number_External_ID__c FROM Account WHERE Account_Number_External_ID__c != null"
migrated_accounts_file = "CSV/OUTPUTS/migrated_accounts_in_salesforce.csv"
sf_cli.query_salesforce_org(org, sf_query, "csv", output_file=f"./{migrated_accounts_file}")

# Step 7. Determine which new contacts don't have a related account
#         migrated into salesforce, report contacts without related account to mssql db
log.info(f"[Check any records with external id already exist sf org: {org}]")
has_loaded_records = os.path.exists(migrated_accounts_file) and os.path.getsize(migrated_accounts_file) > 2

if has_loaded_records:
    print('quote without migrated accounts')
    quote_without_accounts_query = f"""
        SELECT quote_df.*
        FROM quote_df
        ANTI JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_accounts
        ON quote_df.Account_Number_External_ID__c = sf_accounts.Account_Number_External_ID__c
    """
    quote_without_migrated_accounts_df = duck_db.query_records_from_db(connection, quote_without_accounts_query)
else:
    print("no quote has a migrated account")
    quote_without_migrated_accounts_df = quote_df

quote_without_migrated_accounts_file = "CSV/OUTPUTS/quote_without_migrated_accounts_in_salesforce.csv"
quote_without_migrated_accounts_df.to_csv(quote_without_migrated_accounts_file, index = False)

duck_db.sync_csv_to_mssql(
    connection=connection,
    csv_path=quote_without_migrated_accounts_file,
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="plr_1050_quote_without_migrated_accounts",
    key_columns=["Quote_External_ID__c"],
    truncate_if_empty=True,
    is_empty=quote_without_migrated_accounts_df.empty,
)

# Step 8. Find delta net new contacts
log.info("[Isolate delta of new quote to be inserted]")
has_loaded_records = os.path.exists(loaded_quote_file) and os.path.getsize(loaded_quote_file) > 2
if has_loaded_records:
    delta_query = f"""
        SELECT
        sf_accounts.Id AS QuoteAccountId,
        quote_df.Migrated_Record__c,
        quote_df.Quote_External_ID__c,
        quote_df.Name,
        quote_df.StartDate,
        quote_df.Status,
        quote_df.Quote_Lines__c
        FROM quote_df
        INNER JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_accounts
        ON quote_df.Account_Number_External_ID__c = sf_accounts.Account_Number_External_ID__c
        ANTI JOIN read_csv('{loaded_quote_file}', auto_detect=True) AS quote_without_accounts
        ON quote_df.Quote_External_ID__c = quote_without_accounts.Quote_External_ID__c
    """
else:
    delta_query = f"""
        SELECT
        sf_accounts.Id AS QuoteAccountId,
        quote_df.Migrated_Record__c,
        quote_df.Quote_External_ID__c,
        quote_df.Name,
        quote_df.StartDate,
        quote_df.Status,
        quote_df.Quote_Lines__c
        FROM quote_df
        INNER JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_accounts
        ON quote_df.Account_Number_External_ID__c = sf_accounts.Account_Number_External_ID__c
    """

quote_to_insert_df = duck_db.query_records_from_db(connection, delta_query)
quote_to_insert_file = "CSV/INPUTS/quote_to_insert.csv"
quote_to_insert_df.to_csv(quote_to_insert_file, index = False)

# Step 9. Write delta CSV and upload pre-load table
duck_db.replace_table_from_csv(
    connection=connection,
    df=quote_to_insert_df,
    csv_path="./CSV/INPUTS/quote_to_insert.csv",
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="plr_1050_quote_to_insert",
)
if not quote_to_insert_df.empty:
    # Step 10. Upload quote via SF CLI
    success_df, fallout_df = sf_cli.upload_large_dataset(
        df=quote_to_insert_df,
        org=org,
        dml="import",
        record_type="Quote",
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
        csv_path="CSV/RESULTS/insert_migrated_quote_success.csv",
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="rus_1050_inserted_quote",
        key_columns=["Quote_External_ID__c"],
    )
    duck_db.write_and_sync_result(
        connection=connection,
        df=fallout_df,
        csv_path="CSV/RESULTS/insert_migrated_quote_fallout.csv",
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="ruf_1050_inserted_quote",
        key_columns=["Quote_External_ID__c"],
    )
