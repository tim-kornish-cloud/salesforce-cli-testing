"""
Author: Timothy Kornish
Created Date: December 23, 2026
Description:
             Step 1. Set up connection to mssql.
             Step 2. Query records from staging table with duckdb
                     and load results into pandas dataframe.
             Step 3. Add rows that should fallout to test failure response
             Step 4. Query contacts in saleforce
             Step 5. Find already loaded contacts, upload report to mssql
             Step 6. Find delta net new contacts
             Step 7. Write delta CSV and upload pre-load table
             Step 8. Query migrated accounts in Salesforce
             Step 9. Determine which new contacts don't have a related account
                     migrated into salesforce, report contacts without related account to mssql db
             Step 10. Upload contacts via SF CLI
             Step 11. Upload results to mssql tables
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
mssql_table = "SF_CPQ_STG_Contacts"
mssql_alias = "mssql_db"

# set up duck db connection to mssql
connection = duck_db.establish_mssql_duck_db_connection(mssql_server, mssql_database, mssql_trusted_connection, mssql_alias)

# Step 2. Query staging table via DuckDB
contacts_query = f"""
SELECT
    scsc.Name,
    scsa.Account_Number_External_ID__c,
    scsa.Phone,
    scsc.Department,
    scsc.Email,
    scsc.FirstName,
    scsc.Languages__c,
    scsc.LastName,
    scsc.Migrated_Record__c,
    scsc.Title
FROM mssql_db.dbo.SF_CPQ_STG_Contacts scsc
INNER JOIN mssql_db.dbo.SF_CPQ_STG_Accounts scsa
    ON CAST(scsc.AccountId AS VARCHAR) = CAST(scsa.Id AS VARCHAR)
ORDER BY
    CAST(scsa.Account_Number_External_ID__c AS VARCHAR),
    CAST(scsc.Name AS VARCHAR);"""
contacts_df = duck_db.query_records_from_db(connection, contacts_query)

if contacts_df.empty:
    log.info(f"[No contacts to insert found in: {mssql_database}.{mssql_table}]")
    log.info("[Exiting script]")
    sys.exit(0)

# Step 3. Add rows that should fallout to test failure response
log.info("[Add row to contacts df that will fail insert for testing.]")
failing_row = pd.DataFrame(
    [{"FirstName": "failing row contact - no account",
      "LastName": "failing row contact - no account",
      "Account_Number_External_ID__c": "1",
      "Migrated_Record__c": "asdf"},
     {"Name" : "contact that will fail on upload",
      "FirstName" : "failing contact - bad migrated record value",
      "LastName" : "failing contact",
      "Account_Number_External_ID__c" : "018973d3-3ab2-4290-ae00-b72452f5a9b9",
      "Migrated_Record__c" : "this should fail"}]
)
contacts_df = pd.concat([contacts_df, failing_row], ignore_index=True)
duck_db.register_dataframe(connection, contacts_df, "contacts_df")

# Step 4. Query contacts in Salesforce
org = "RCA-testing"
sf_query = "SELECT Id, Name, FirstName, LastName, Email FROM Contact WHERE Account.Account_Number_External_ID__c != null"
loaded_contacts_file = "CSV/OUTPUTS/contacts_in_salesforce.csv"
sf_cli.query_salesforce_org(org, sf_query, "csv", output_file=f"./{loaded_contacts_file}")

# Step 5. Find already loaded contacts, upload report to mssql
log.info(f"[Check any records with external id already exist sf org: {org}]")
has_loaded_records = os.path.exists(loaded_contacts_file) and os.path.getsize(loaded_contacts_file) > 2

if has_loaded_records:
    print('loaded contacts')
    loaded_contacts_query = f"""
        SELECT sf_contacts.*
        FROM contacts_df
        INNER JOIN '{loaded_contacts_file}' AS sf_contacts
        ON contacts_df.FirstName = sf_contacts.FirstName AND contacts_df.LastName = sf_contacts.LastName
    """
    contacts_already_loaded_df = duck_db.query_records_from_db(connection, loaded_contacts_query)

    duck_db.sync_csv_to_mssql(
        connection=connection,
        csv_path=loaded_contacts_file,
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="plr_1030_contacts_already_loaded",
        key_columns=["FirstName", "LastName"],
        truncate_if_empty=True,
        is_empty=contacts_already_loaded_df.empty,
    )


# Step 6. Query migrated accounts in Salesforce
sf_query = "SELECT Id, Account_Number_External_ID__c FROM Account WHERE Account_Number_External_ID__c != null"
migrated_accounts_file = "CSV/OUTPUTS/migrated_accounts_in_salesforce.csv"
sf_cli.query_salesforce_org(org, sf_query, "csv", output_file=f"./{migrated_accounts_file}")

# Step 7. Determine which new contacts don't have a related account
#         migrated into salesforce, report contacts without related account to mssql db
log.info(f"[Check any records with external id already exist sf org: {org}]")
has_loaded_records = os.path.exists(migrated_accounts_file) and os.path.getsize(migrated_accounts_file) > 2

print(contacts_df.head())

if has_loaded_records:
    print('contacts without migrated accounts')
    contacts_without_accounts_query = f"""
        SELECT contacts_df.*
        FROM contacts_df
        ANTI JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_accounts
        ON contacts_df.Account_Number_External_ID__c = sf_accounts.Account_Number_External_ID__c
    """
    contacts_without_migrated_accounts_df = duck_db.query_records_from_db(connection, contacts_without_accounts_query)
else:
    print("no contact has a migrated account")
    contacts_without_migrated_accounts_df = contacts_df

contacts_without_migrated_accounts_file = "CSV/OUTPUTS/contacts_without_migrated_accounts_in_salesforce.csv"
contacts_without_migrated_accounts_df.to_csv(contacts_without_migrated_accounts_file, index = False)

duck_db.sync_csv_to_mssql(
    connection=connection,
    csv_path=contacts_without_migrated_accounts_file,
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="plr_1030_contacts_without_migrated_accounts",
    key_columns=["FirstName", "LastName"],
    truncate_if_empty=True,
    is_empty=contacts_without_migrated_accounts_df.empty,
)

# Step 8. Find delta net new contacts
log.info("[Isolate delta of new contacts to be inserted]")
has_loaded_records = os.path.exists(loaded_contacts_file) and os.path.getsize(loaded_contacts_file) > 2
if has_loaded_records:
    delta_query = f"""
        SELECT
        sf_accounts.Id AS AccountId,
        contacts_df.Phone,
        contacts_df.Department,
        contacts_df.Email,
        contacts_df.FirstName,
        contacts_df.Languages__c,
        contacts_df.LastName,
        contacts_df.Migrated_Record__c,
        contacts_df.Title
        FROM contacts_df
        INNER JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_accounts
        ON contacts_df.Account_Number_External_ID__c = sf_accounts.Account_Number_External_ID__c
        ANTI JOIN read_csv('{loaded_contacts_file}', auto_detect=True) AS contacts_without_accounts
        ON contacts_df.FirstName = contacts_without_accounts.FirstName AND contacts_df.LastName = contacts_without_accounts.LastName
    """
else:
    delta_query = f"""
        SELECT
        sf_accounts.Id AS AccountId,
        contacts_df.Phone,
        contacts_df.Department,
        contacts_df.Email,
        contacts_df.FirstName,
        contacts_df.Languages__c,
        contacts_df.LastName,
        contacts_df.Migrated_Record__c,
        contacts_df.Title
        FROM contacts_df
        INNER JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_accounts
        ON contacts_df.Account_Number_External_ID__c = sf_accounts.Account_Number_External_ID__c
    """
contacts_to_insert_df = duck_db.query_records_from_db(connection, delta_query)
contacts_to_insert_file = "CSV/INPUTS/contacts_to_insert.csv"
contacts_to_insert_df.to_csv(contacts_to_insert_file, index = False)
# Step 9. Write delta CSV and upload pre-load table
duck_db.replace_table_from_csv(
    connection=connection,
    df=contacts_to_insert_df,
    csv_path="./CSV/INPUTS/contacts_to_insert.csv",
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="plr_1030_contacts_to_insert",
)
if not contacts_to_insert_df.empty:
    # Step 10. Upload contacts via SF CLI
    success_df, fallout_df = sf_cli.upload_large_dataset(
        df=contacts_to_insert_df,
        org=org,
        dml="import",
        record_type="Contact",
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
        csv_path="CSV/RESULTS/insert_migrated_contact_success.csv",
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="rus_1030_inserted_contacts",
        key_columns=["FirstName", "LastName"],
    )
    duck_db.write_and_sync_result(
        connection=connection,
        df=fallout_df,
        csv_path="CSV/RESULTS/insert_migrated_contact_fallout.csv",
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="ruf_1030_inserted_contacts",
        key_columns=["FirstName", "LastName"],
    )
