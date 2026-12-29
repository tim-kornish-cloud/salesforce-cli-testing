"""
Author: Timothy Kornish
Created Date: December 23, 2026
Description:
             Step 1. Set up connection to mssql.
             Step 2. Query records from staging table with duckdb
                     and load results into pandas dataframe.
             Step 3. Add row that should fallout to test failure response
             Step 4. Query opportunities in saleforce
             Step 5. Find already loaded opportunities, upload report to mssql
             Step 6. Find delta net new opportunities
             Step 7. Query accounts in Salesforce
             Step 8. Determine which new opportunities don't have a related account
                     migrated into salesforce, report opportunities without related account to mssql db
             Step 9. process opportunities with a related migrated account into salesforce
                     using sf cli to upload opportunity data into sf org and retrieve results.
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
mssql_table = "SF_CPQ_STG_Accounts"
mssql_alias = "mssql_db"

# set up duck db connection to mssql
connection = duck_db.establish_mssql_duck_db_connection(mssql_server, mssql_database, mssql_trusted_connection, mssql_alias)

# Step 2. Query staging table via DuckDB
opportunity_query = f"""
SELECT
  scso.Name,
  scsa.Account_Number_External_ID__c,
  scso.Amount,
  scso.CloseDate,
  scso.Description,
  scso.Migrated_Record__c,
  scso.Opportunity_External_ID__c,
  scso.StageName
FROM mssql_db.dbo.SF_CPQ_STG_Opportunitys scso
INNER JOIN mssql_db.dbo.SF_CPQ_STG_Accounts scsa
ON CAST(scso.AccountId AS VARCHAR) = CAST(scsa.Id AS VARCHAR)
ORDER BY
CAST(scsa.Account_Number_External_ID__c AS VARCHAR),
CAST(scso.Opportunity_External_ID__c AS VARCHAR);"""
opportunity_df = duck_db.query_records_from_db(connection, opportunity_query)

if opportunity_df.empty:
    log.info(f"[No contacts to insert found in: {mssql_database}.{mssql_table}]")
    log.info("[Exiting script]")
    sys.exit(0)

# Step 3. Add rows that should fallout to test failure response
log.info("[Add row to contacts df that will fail insert for testing.]")
failing_row = pd.DataFrame(
    [{"Name": "failing row opp",
      "StageName" : "Negotiation/Review",
      "Opportunity_External_ID__c": "1",
      "Migrated_Record__c": "asdf"}]
)
opportunity_df = pd.concat([opportunity_df, failing_row], ignore_index=True)
duck_db.register_dataframe(connection, opportunity_df, "opportunity_df")

# Step 4. Query contacts in Salesforce
org = "RCA-testing"
sf_query = """SELECT Id, Name, StageName, CloseDate, Opportunity_External_ID__c, Account.Account_Number_External_ID__c
              FROM Opportunity
              WHERE Opportunity_External_ID__c != NULL
              AND Account.Account_Number_External_ID__c != NULL"""
loaded_opportunity_file = "CSV/OUTPUTS/opportunity_in_salesforce.csv"
sf_cli.query_salesforce_org(org, sf_query, "csv", output_file=f"./{loaded_opportunity_file}")

# Step 5. Find already loaded opportunity, upload report to mssql
log.info(f"[Check any records with external id already exist sf org: {org}]")
has_loaded_records = os.path.exists(loaded_opportunity_file) and os.path.getsize(loaded_opportunity_file) > 2

if has_loaded_records:
    print('loaded opportunity')
    loaded_opportunity_query = f"""
        SELECT sf_opportunity.*
        FROM opportunity_df
        INNER JOIN '{loaded_opportunity_file}' AS sf_opportunity
        ON opportunity_df.Opportunity_External_ID__c = sf_opportunity.Opportunity_External_ID__c
    """
    opportunity_already_loaded_df = duck_db.query_records_from_db(connection, loaded_opportunity_query)

    duck_db.sync_csv_to_mssql(
        connection=connection,
        csv_path=loaded_opportunity_file,
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="plr_1040_opportunity_already_loaded",
        key_columns=["Opportunity_External_ID__c"],
        truncate_if_empty=True,
        is_empty=opportunity_already_loaded_df.empty,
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
    print('opportunity without migrated accounts')
    opportunity_without_accounts_query = f"""
        SELECT opportunity_df.*
        FROM opportunity_df
        ANTI JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_accounts
        ON opportunity_df.Account_Number_External_ID__c = sf_accounts.Account_Number_External_ID__c
    """
    opportunity_without_migrated_accounts_df = duck_db.query_records_from_db(connection, opportunity_without_accounts_query)
else:
    print("no opportunity has a migrated account")
    opportunity_without_migrated_accounts_df = opportunity_df

opportunity_without_migrated_accounts_file = "CSV/OUTPUTS/opportunity_without_migrated_accounts_in_salesforce.csv"
opportunity_without_migrated_accounts_df.to_csv(opportunity_without_migrated_accounts_file, index = False)

duck_db.sync_csv_to_mssql(
    connection=connection,
    csv_path=opportunity_without_migrated_accounts_file,
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="plr_1040_opportunity_without_migrated_accounts",
    key_columns=["Opportunity_External_ID__c"],
    truncate_if_empty=True,
    is_empty=opportunity_without_migrated_accounts_df.empty,
)
# Step 8. Find delta net new contacts
log.info("[Isolate delta of new opportunity to be inserted]")
has_loaded_records = os.path.exists(loaded_opportunity_file) and os.path.getsize(loaded_opportunity_file) > 2
if has_loaded_records:
    delta_query = f"""
        SELECT
        sf_accounts.Id AS AccountId,
        opportunity_df.Name,
        opportunity_df.Amount,
        opportunity_df.CloseDate,
        opportunity_df.Description,
        opportunity_df.Migrated_Record__c,
        opportunity_df.Opportunity_External_ID__c,
        opportunity_df.StageName
        FROM opportunity_df
        INNER JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_accounts
        ON opportunity_df.Account_Number_External_ID__c = sf_accounts.Account_Number_External_ID__c
        ANTI JOIN read_csv('{loaded_opportunity_file}', auto_detect=True) AS opportunity_without_accounts
        ON opportunity_df.Opportunity_External_ID__c = opportunity_without_accounts.Opportunity_External_ID__c
    """
else:
    delta_query = f"""
        SELECT
        sf_accounts.Id AS AccountId,
        opportunity_df.Name,
        opportunity_df.Amount,
        opportunity_df.CloseDate,
        opportunity_df.Description,
        opportunity_df.Migrated_Record__c,
        opportunity_df.Opportunity_External_ID__c,
        opportunity_df.StageName
        FROM opportunity_df
        INNER JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_accounts
        ON opportunity_df.Account_Number_External_ID__c = sf_accounts.Account_Number_External_ID__c
    """

opportunity_to_insert_df = duck_db.query_records_from_db(connection, delta_query)
opportunity_to_insert_file = "CSV/INPUTS/opportunity_to_insert.csv"
opportunity_to_insert_df.to_csv(opportunity_to_insert_file, index = False)

# Step 9. Write delta CSV and upload pre-load table
duck_db.replace_table_from_csv(
    connection=connection,
    df=opportunity_to_insert_df,
    csv_path="./CSV/INPUTS/opportunity_to_insert.csv",
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="plr_1040_opportunity_to_insert",
)
if not opportunity_to_insert_df.empty:
    # Step 10. Upload opportunity via SF CLI
    success_df, fallout_df = sf_cli.upload_large_dataset(
        df=opportunity_to_insert_df,
        org=org,
        dml="import",
        record_type="Opportunity",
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
        csv_path="CSV/RESULTS/insert_migrated_opportunity_success.csv",
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="rus_1040_inserted_opportunity",
        key_columns=["Opportunity_External_ID__c"],
    )
    duck_db.write_and_sync_result(
        connection=connection,
        df=fallout_df,
        csv_path="CSV/RESULTS/insert_migrated_opportunity_fallout.csv",
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="ruf_1040_inserted_opportunity",
        key_columns=["Opportunity_External_ID__c"],
    )
