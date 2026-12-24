"""
Author: Timothy Kornish
Created Date: December 23, 2026
Description:
             Step 1. Set up connection to mssql.
             Step 2. Query records from staging table with duckdb
                     and load results into pandas dataframe.
             Step 3. Add row that should fallout to test failure response
             Step 4. Query contacts in saleforce
             Step 5. Find already loaded contacts, upload report to mssql
             Step 6. Find delta net new contacts
             Step 7. Query accounts in Salesforce
             Step 8. Determine which new contacts don't have a related account
                     migrated into salesforce, report contacts without related account to mssql db
             Step 9. process contacts with a related migrated account into salesforce
                     using sf cli to upload contact data into sf org and retrieve results.
             Step 10. Upload results to mssql tables
"""
import os
import sys
import logging as log
import coloredlogs
import pandas as pd
from dotenv import load_dotenv

# pull in utility classes to use duckdb
from duckdb_sf_cli_utilities import SF_CLI_Utility, DuckDB_Utility

# Loads variables from .env into the environment before initializing clients
load_dotenv()
coloredlogs.install(level=os.getenv("LOG_LEVEL", "INFO"))

# create instance of duckdb utility class
duck_db = DuckDB_Utility()
# create instance of sf cli utility class
sf_cli = SF_CLI_Utility()

# ------------------------------------------------------------------------------
# Step 1. set up connection to mssql.
# ------------------------------------------------------------------------------

mssql_server = os.getenv("MSSQL_SERVER")
mssql_database = os.getenv("MSSQL_RCA_DATABASE")
mssql_trusted_connection = os.getenv("MSSQL_TRUSTED_CONNECTION")
mssql_schema = "dbo"
mssql_table = "SF_CPQ_STG_Contacts"  # confirm exact staging table name
mssql_alias = "mssql_db"
org = "RCA-testing"

connection = duck_db.establish_mssql_duck_db_connection(
    mssql_server, mssql_database, mssql_trusted_connection, mssql_alias
)

# ------------------------------------------------------------------------------
# Step 2. query records from staging table with duckdb
#         and load results into pandas dataframe.
# ------------------------------------------------------------------------------

contacts_query = f"""
SELECT
    FirstName,
    LastName,
    Email,
    Contact_External_ID__c,
    Account_Number_External_ID__c,
    CASE
        WHEN Migrated_Record__c IN ('1', 'true', 'TRUE') THEN TRUE
        WHEN Migrated_Record__c IN ('0', 'false', 'FALSE') THEN FALSE
        ELSE NULL
    END AS Migrated_Record__c
FROM {mssql_alias}.{mssql_schema}.{mssql_table}
ORDER BY Contact_External_ID__c
LIMIT 50;
"""

contacts_df = duck_db.query_records_from_db(connection, contacts_query)

if contacts_df.empty:
    log.info(f"[No contacts to insert found in: {mssql_database}.{mssql_table}]")
    log.info("[Exiting script]")
    sys.exit(0)

# ------------------------------------------------------------------------------
# Step 3. Add row that should fallout to test failure response
# ------------------------------------------------------------------------------

if os.getenv("INCLUDE_TEST_FALLOUT", "false").lower() == "true":
    log.info("[Add row to contacts df that will fail insert for testing.]")
    failing_row = pd.DataFrame([{
        "FirstName": "Test",
        "LastName": None,  # LastName is required on Contact
        "Email": "not-an-email",
        "Contact_External_ID__c": "CONTACT-FAIL-1",
        "Account_Number_External_ID__c": "MISSING-ACCT-1",
        "Migrated_Record__c": "asdf",
    }])
    contacts_df = pd.concat([contacts_df, failing_row], ignore_index=True)

duck_db.register_dataframe(connection, contacts_df, "contacts_df")

# ------------------------------------------------------------------------------
# Step 4. query contacts in saleforce
# ------------------------------------------------------------------------------

os.makedirs("./CSV/OUTPUTS", exist_ok=True)
os.makedirs("./CSV/INPUTS", exist_ok=True)
os.makedirs("./CSV/RESULTS", exist_ok=True)

contacts_sf_file = "./CSV/OUTPUTS/contacts_in_salesforce.csv"
contact_query = (
    "SELECT Id, Contact_External_ID__c "
    "FROM Contact WHERE Contact_External_ID__c != null"
)
sf_cli.query_salesforce_org(org, contact_query, "csv", output_file=contacts_sf_file)

# ------------------------------------------------------------------------------
# Step 5. find already loaded contacts, upload report to mssql
# ------------------------------------------------------------------------------

log.info(f"[Check any contacts with external id already exist in sf org: {org}]")
sf_contacts_df = pd.read_csv(contacts_sf_file) if os.path.exists(contacts_sf_file) and os.path.getsize(contacts_sf_file) > 0 else pd.DataFrame()

if sf_contacts_df.empty or "Contact_External_ID__c" not in sf_contacts_df.columns:
    contacts_already_loaded_df = pd.DataFrame()
else:
    duck_db.register_dataframe(connection, sf_contacts_df, "sf_contacts_df")
    loaded_contacts_query = """
    SELECT DISTINCT
        sf_c.Id,
        sf_c.Contact_External_ID__c
    FROM contacts_df
    INNER JOIN sf_contacts_df AS sf_c
        ON contacts_df.Contact_External_ID__c = sf_c.Contact_External_ID__c
    """
    contacts_already_loaded_df = duck_db.query_records_from_db(connection, loaded_contacts_query)

pre_load_contacts_table = "plr_1010_contacts_already_loaded"
table_exists = duck_db.check_if_table_exists(connection, mssql_alias, mssql_schema, pre_load_contacts_table)

if contacts_already_loaded_df.empty:
    if table_exists:
        duck_db.truncate_table_in_db(connection, mssql_alias, mssql_schema, pre_load_contacts_table)
    log.info(f"[No already-loaded contacts to report to: {pre_load_contacts_table}]")
else:
    duck_db.register_dataframe(connection, contacts_already_loaded_df, "contacts_already_loaded_df")
    if not table_exists:
        duck_db.execute_dml_query(
            connection,
            f"CREATE TABLE {mssql_alias}.{mssql_schema}.{pre_load_contacts_table} AS "
            f"SELECT * FROM contacts_already_loaded_df;"
        )
    else:
        duck_db.execute_dml_query(
            connection,
            f"""
            INSERT INTO {mssql_alias}.{mssql_schema}.{pre_load_contacts_table}
            SELECT src.*
            FROM contacts_already_loaded_df AS src
            WHERE NOT EXISTS (
                SELECT 1
                FROM {mssql_alias}.{mssql_schema}.{pre_load_contacts_table} AS tgt
                WHERE tgt.Contact_External_ID__c = src.Contact_External_ID__c
            );
            """
        )

# ------------------------------------------------------------------------------
# Step 6. Find delta net new contacts
# ------------------------------------------------------------------------------

log.info("[Isolate delta of net new Contacts to be inserted]")
if contacts_already_loaded_df.empty:
    net_new_contacts_df = contacts_df.copy()
else:
    delta_query = """
    SELECT contacts_df.*
    FROM contacts_df
    ANTI JOIN contacts_already_loaded_df AS loaded
        ON contacts_df.Contact_External_ID__c = loaded.Contact_External_ID__c
    """
    net_new_contacts_df = duck_db.query_records_from_db(connection, delta_query)

if net_new_contacts_df.empty:
    log.info("[No net new contacts to process. Exiting script.]")
    sys.exit(0)

duck_db.register_dataframe(connection, net_new_contacts_df, "net_new_contacts_df")

# ------------------------------------------------------------------------------
# Step 7. Query accounts in Salesforce
# ------------------------------------------------------------------------------

accounts_sf_file = "./CSV/OUTPUTS/accounts_in_salesforce_for_contacts.csv"
account_query = (
    "SELECT Id, Account_Number_External_ID__c "
    "FROM Account WHERE Account_Number_External_ID__c != null"
)
sf_cli.query_salesforce_org(org, account_query, "csv", output_file=accounts_sf_file)

sf_accounts_df = pd.read_csv(accounts_sf_file) if os.path.exists(accounts_sf_file) and os.path.getsize(accounts_sf_file) > 0 else pd.DataFrame()
if not sf_accounts_df.empty:
    duck_db.register_dataframe(connection, sf_accounts_df, "sf_accounts_df")

# ------------------------------------------------------------------------------
# Step 8. Determine which new contacts don't have a related account migrated
#         into salesforce, report contacts without related account to mssql db
# ------------------------------------------------------------------------------

if sf_accounts_df.empty or "Account_Number_External_ID__c" not in sf_accounts_df.columns:
    contacts_missing_account_df = net_new_contacts_df.copy()
    contacts_ready_df = pd.DataFrame(columns=list(net_new_contacts_df.columns) + ["AccountId"])
else:
    missing_acct_query = """
    SELECT c.*
    FROM net_new_contacts_df AS c
    ANTI JOIN sf_accounts_df AS a
        ON c.Account_Number_External_ID__c = a.Account_Number_External_ID__c
    """
    contacts_missing_account_df = duck_db.query_records_from_db(connection, missing_acct_query)

    ready_query = """
    SELECT
        c.*,
        a.Id AS AccountId
    FROM net_new_contacts_df AS c
    INNER JOIN sf_accounts_df AS a
        ON c.Account_Number_External_ID__c = a.Account_Number_External_ID__c
    """
    contacts_ready_df = duck_db.query_records_from_db(connection, ready_query)

missing_acct_table = "plr_1010_contacts_missing_account"
missing_table_exists = duck_db.check_if_table_exists(connection, mssql_alias, mssql_schema, missing_acct_table)

if contacts_missing_account_df.empty:
    if missing_table_exists:
        duck_db.truncate_table_in_db(connection, mssql_alias, mssql_schema, missing_acct_table)
else:
    contacts_missing_account_df.to_csv("./CSV/INPUTS/contacts_missing_account.csv", index=False)
    duck_db.register_dataframe(connection, contacts_missing_account_df, "contacts_missing_account_df")
    if not missing_table_exists:
        duck_db.execute_dml_query(
            connection,
            f"CREATE TABLE {mssql_alias}.{mssql_schema}.{missing_acct_table} AS "
            f"SELECT * FROM contacts_missing_account_df;"
        )
    else:
        duck_db.execute_dml_query(
            connection,
            f"""
            INSERT INTO {mssql_alias}.{mssql_schema}.{missing_acct_table}
            SELECT src.*
            FROM contacts_missing_account_df AS src
            WHERE NOT EXISTS (
                SELECT 1
                FROM {mssql_alias}.{mssql_schema}.{missing_acct_table} AS tgt
                WHERE tgt.Contact_External_ID__c = src.Contact_External_ID__c
            );
            """
        )

if contacts_ready_df.empty:
    log.info("[No net new contacts have a related Salesforce Account. Exiting script.]")
    sys.exit(0)

contacts_to_insert_file = "./CSV/INPUTS/contacts_to_insert.csv"
contacts_ready_df.to_csv(contacts_to_insert_file, index=False)

# ------------------------------------------------------------------------------
# Step 9. process contacts with a related migrated account into salesforce
#         using sf cli to upload contact data into sf org and retrieve results.
# ------------------------------------------------------------------------------

success_df, fallout_df = sf_cli.upload_large_dataset(
    df=contacts_ready_df,
    org=org,
    dml="import",
    record_type="Contact",
    wait_time="10",
    batch_size=10,
    use_multithreading=True,
    cleanup_batches=True,
)

# ------------------------------------------------------------------------------
# Step 10. Upload results to mssql tables
# ------------------------------------------------------------------------------

def write_result_table(df: pd.DataFrame, csv_path: str, table_name: str) -> None:
    if df is None or df.empty:
        log.info(f"[No records to write for {table_name}]")
        return
    df.to_csv(csv_path, index=False)
    duck_db.register_dataframe(connection, df, "result_df")
    exists = duck_db.check_if_table_exists(connection, mssql_alias, mssql_schema, table_name)
    if not exists:
        duck_db.execute_dml_query(
            connection,
            f"""CREATE TABLE {mssql_alias}.{mssql_schema}.{table_name} AS
            SELECT * FROM result_df;"""
        )
    else:
        duck_db.execute_dml_query(
            connection,
            f"""
            INSERT INTO {mssql_alias}.{mssql_schema}.{table_name}
            SELECT src.*
            FROM result_df AS src
            WHERE NOT EXISTS (
                SELECT 1
                FROM {mssql_alias}.{mssql_schema}.{table_name} AS tgt
                WHERE tgt.Contact_External_ID__c = src.Contact_External_ID__c
            );
            """
        )

write_result_table(
    success_df,
    "./CSV/RESULTS/insert_migrated_contact_success.csv",
    "rus_1010_inserted_contacts",
)
write_result_table(
    fallout_df,
    "./CSV/RESULTS/insert_migrated_contact_fallout.csv",
    "ruf_1010_inserted_contacts",
)
