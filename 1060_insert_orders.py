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
             Step 6. Query migrated accounts in Salesforce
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
CAST(scsa.Account_Number_External_ID__c AS VARCHAR(255)) AS Account_Number_External_ID__c,
CAST(scsq.Quote_External_ID__c AS VARCHAR(255)) AS Order_External_ID__c,
CAST(scsq.Quote_External_ID__c AS VARCHAR(255)) AS CPQ_Migrated_Order_Id__c,
CAST(scsq.Quote_External_ID__c AS VARCHAR(255)) AS Name,
scso.EffectiveDate,
scso.EndDate,
scso.Type,
'Draft' AS 'Status',
'1070 Lombard St' AS 'BillingStreet',
'San Francisco' AS 'BillingCity',
'CA' AS 'BillingState',
'94109' AS 'BillingPostalCode',
'United States' AS 'BillingCountry'
FROM mssql_db.dbo.SF_CPQ_STG_Order as scso
INNER JOIN mssql_db.dbo.SF_CPQ_STG_SBQQ__Quote__c as scsq
	ON CAST(scso.SBQQ__Quote__c AS VARCHAR(100)) = CAST(scsq.Id AS VARCHAR(100))
INNER JOIN mssql_db.dbo.SF_CPQ_STG_Accounts scsa
    ON CAST(scso.AccountId AS VARCHAR(100)) = CAST(scsa.Id AS VARCHAR(100));"""
order_df = duck_db.query_records_from_db(connection, order_query)

if order_df.empty:
    log.info(f"[No contacts to insert found in: {mssql_database}.{mssql_table}]")
    log.info("[Exiting script]")
    sys.exit(0)

# Step 3. Add rows that should fallout to test failure response
log.info("[Add row to contacts df that will fail insert for testing.]")
failing_row = pd.DataFrame(
    [{"Account_Number_External_ID__c" : "1",
      "Status" : "New",
      "Order_External_ID__c": "failing order"},
      {"Account_Number_External_ID__c" : "00c6e0fe-1a46-467a-9106-a1f7fe7fcacf",
      "Status" : "Invalid status",
      "Order_External_ID__c": "failing order"}]
)
order_df = pd.concat([order_df, failing_row], ignore_index=True)
duck_db.register_dataframe(connection, order_df, "order_df")

# Step 4. Query orders in Salesforce
org = "RCA-testing"
sf_query = """SELECT
                Id,
                Name,
                Order_External_ID__c,
                Account.Account_Number_External_ID__c,
                EffectiveDate,
                EndDate,
                Status,
                Type,
                BillingCity,
                BillingCountry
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
        table_name="plr_1060_order_already_loaded",
        key_columns=["Order_External_ID__c"],
        truncate_if_empty=True,
        is_empty=order_already_loaded_df.empty,
    )

# Step 6. Query migrated accounts in Salesforce
sf_query = "SELECT Id, Account_Number_External_ID__c FROM Account WHERE Account_Number_External_ID__c != null"
migrated_accounts_file = "CSV/OUTPUTS/migrated_accounts_in_salesforce.csv"
sf_cli.query_salesforce_org(org, sf_query, "csv", output_file=f"./{migrated_accounts_file}")

# Step 7. Determine which new contacts don't have a related account
#         migrated into salesforce, report contacts without related account to mssql db
log.info(f"[Check any records with external id already exist sf org: {org}]")
has_loaded_accounts = os.path.exists(migrated_accounts_file) and os.path.getsize(migrated_accounts_file) > 2


if has_loaded_accounts:
    print('order without migrated accounts')
    order_without_accounts_query = f"""
        SELECT order_df.*
        FROM order_df
        ANTI JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_accounts
        ON order_df.Account_Number_External_ID__c = sf_accounts.Account_Number_External_ID__c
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
    table_name="plr_1060_order_without_migrated_accounts",
    key_columns=["Order_External_ID__c"],
    truncate_if_empty=True,
    is_empty=order_without_migrated_accounts_df.empty,
)



# Step 7.25. Query migrated contacts in Salesforce
sf_query = "SELECT Id, FirstName, LastName, Account.Account_Number_External_ID__c FROM Contact WHERE Account.Account_Number_External_ID__c != null"
migrated_contacts_file = "CSV/OUTPUTS/migrated_contacts_in_salesforce.csv"
sf_cli.query_salesforce_org(org, sf_query, "csv", output_file=f"./{migrated_contacts_file}")

# Step 7.5. keep first contact per account, sorting by LastName
#           output results back to csv file
contacts_df = pd.read_csv(migrated_contacts_file)
contacts_df["_last_sort"] = contacts_df["LastName"].fillna("").str.lower()
acct_col = "Account.Account_Number_External_ID__c"
one_contact_per_account_df = contacts_df.sort_values("LastName", na_position="last").groupby(acct_col, as_index=False, dropna=False).first()
one_contact_per_account_df.rename(columns = {"Account.Account_Number_External_ID__c" :  "Account_Number_External_ID__c",
                                             "Id" : "BillToContactId"}, inplace = True)
print(one_contact_per_account_df.head())
print(len(one_contact_per_account_df))

one_contact_per_account_df.to_csv(migrated_contacts_file, index = False)

order_without_contacts_query = f"""
    SELECT
    order_df.*
    FROM order_df
    ANTI JOIN read_csv('{migrated_contacts_file}', auto_detect=True) AS sf_contacts
    ON order_df.Account_Number_External_ID__c = sf_contacts.Account_Number_External_ID__c
"""
order_without_migrated_contacts_df = duck_db.query_records_from_db(connection, order_without_contacts_query)
print(order_without_migrated_contacts_df.head())

order_without_migrated_contacts_file = "CSV/OUTPUTS/order_without_migrated_contacts_in_salesforce.csv"
order_without_migrated_contacts_df.to_csv(order_without_migrated_contacts_file, index = False)

duck_db.sync_csv_to_mssql(
    connection=connection,
    csv_path=order_without_migrated_contacts_file,
    alias=mssql_alias,
    schema=mssql_schema,
    table_name="plr_1060_order_without_migrated_contacts",
    key_columns=["Order_External_ID__c"],
    truncate_if_empty=True,
    is_empty=order_without_migrated_contacts_df.empty,
)

# Step 7.75. query pricebook where isStandard = True
sf_query = "SELECT Id FROM Pricebook2 WHERE IsStandard = TRUE"
pricebook2_file = "CSV/OUTPUTS/pricebook_in_salesforce.csv"
sf_cli.query_salesforce_org(org, sf_query, "csv", output_file=f"./{pricebook2_file}")

# Step 8. Find delta net new contacts
log.info("[Isolate delta of new order to be inserted]")
has_loaded_records = os.path.exists(loaded_order_file) and os.path.getsize(loaded_order_file) > 2
if has_loaded_records:
    delta_query = f"""
        SELECT
        sf_accounts.Id AS AccountId,
        order_df.Order_External_ID__c,
        order_df.CPQ_Migrated_Order_Id__c,
        order_df.Name,
        order_df.EffectiveDate,
        order_df.EndDate,
        order_df.Status,
        order_df.Type,
        order_df.BillingStreet,
        order_df.BillingCity,
        order_df.BillingState,
        order_df.BillingPostalCode,
        order_df.BillingCountry,
        sf_contacts.BillToContactId,
        pricebook2.Id AS Pricebook2Id
        FROM order_df
        INNER JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_accounts
        ON order_df.Account_Number_External_ID__c = sf_accounts.Account_Number_External_ID__c
        INNER JOIN read_csv('{migrated_contacts_file}', auto_detect=True) AS sf_contacts
        ON order_df.Account_Number_External_ID__c = sf_contacts.Account_Number_External_ID__c
        CROSS JOIN read_csv('{pricebook2_file}') as pricebook2
        ANTI JOIN read_csv('{loaded_order_file}', auto_detect=True) AS order_without_accounts
        ON order_df.Order_External_ID__c = order_without_accounts.Order_External_ID__c
    """
else:
    delta_query = f"""
        SELECT
        sf_accounts.Id AS AccountId,
        order_df.Order_External_ID__c,
        order_df.CPQ_Migrated_Order_Id__c,
        order_df.Name,
        order_df.EffectiveDate,
        order_df.EndDate,
        order_df.Status,
        order_df.Type,
        order_df.BillingStreet,
        order_df.BillingCity,
        order_df.BillingState,
        order_df.BillingPostalCode,
        order_df.BillingCountry,
        sf_contacts.BillToContactId,
        pricebook2.Id AS Pricebook2Id
        FROM order_df
        INNER JOIN read_csv('{migrated_accounts_file}', auto_detect=True) AS sf_accounts
        ON order_df.Account_Number_External_ID__c = sf_accounts.Account_Number_External_ID__c
        INNER JOIN read_csv('{migrated_contacts_file}', auto_detect=True) AS sf_contacts
        ON order_df.Account_Number_External_ID__c = sf_contacts.Account_Number_External_ID__c
        CROSS JOIN read_csv('{pricebook2_file}') as pricebook2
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
    table_name="plr_1060_order_to_insert",
)
if not order_to_insert_df.empty:
    # Step 10. Upload order via SF CLI
    success_df, fallout_df = sf_cli.upload_large_dataset(
        df=order_to_insert_df,
        org=org,
        dml="import",
        record_type="Order",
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
        csv_path="CSV/RESULTS/insert_migrated_order_success.csv",
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="rus_1060_inserted_order",
        key_columns=["Order_External_ID__c"],
    )
    duck_db.write_and_sync_result(
        connection=connection,
        df=fallout_df,
        csv_path="CSV/RESULTS/insert_migrated_order_fallout.csv",
        alias=mssql_alias,
        schema=mssql_schema,
        table_name="ruf_1060_inserted_order",
        key_columns=["Order_External_ID__c"],
    )
