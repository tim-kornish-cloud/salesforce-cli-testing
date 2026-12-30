"""
Author: Timothy Kornish
CreatedDate: December 21, 2026
Description: setup data validation tests to confirm the migrated data is
             uploaded as expected and not errors other than what is
             established on the reporting tables in mssql.

             Test 1. Test migrated accounts
             Test 2. Test migrated contacts
             Test 3. Test migrated Opportunity
             Test 4. Test migrated Quote
"""

from duckdb_sf_cli_utilities import SF_CLI_Utility, DuckDB_Utility
import pandas as pd
from pandas.testing import assert_frame_equal
import pytest
from pathlib import Path

# create instance of duckdb utility class
duck_db = DuckDB_Utility()
# create instance of sf cli utility class
sf_cli = SF_CLI_Utility()


#-------------------------------------------------------------------------------
# Test 1. validate accounts migrated as expected
#-------------------------------------------------------------------------------

def test_migrated_accounts(setup_mssql_duckdb_connection):
    """
    Description: Assert the Source accounts in mssql are correctly migrated to
                 the correlating accounts in SF org.

                Step 1. Query and retrieve Accounts from SF org
                Step 2. Query Account records from mssql that are in sf data set
                Step 3. transform mssql accounts to match format of sf accounts
                Step 4. assert frame equal to validate records are migrated correctly
    """

    #---------------------------------------------------------------------------
    # Step 1. Query and retrieve Accounts from SF org
    #---------------------------------------------------------------------------

    # set up connection for duckdb to interact with mssql
    connection = setup_mssql_duckdb_connection
    # set sf org to query accounts from
    sf_org = "RCA-testing"
    # set query of accounts with field to perform join on
    query = """SELECT
                Name,
                Account_Number_External_ID__c,
                Migrated_Record__c,
                AnnualRevenue
              FROM Account
              WHERE Account_Number_External_ID__c != NULL
              ORDER BY Account_Number_External_ID__c"""
    # set output file for accounts currently in salesforce org
    accounts_output_file = "./CSV/TESTS/accounts_in_salesforce.csv"
    # set result format to csv
    result_format = "csv"
    # generate csv of accounts currently in salesforce
    sf_cli.query_salesforce_org(sf_org, query, result_format, output_file = accounts_output_file)
    # load query results from csv into dataframe for comparison
    sf_accounts_df = pd.read_csv(accounts_output_file)

    #---------------------------------------------------------------------------
    # Step 2. Query Account records from mssql that are in sf data set
    #---------------------------------------------------------------------------

    # duck db query mssql records and only keep accounts that exist in sf account csv
    # set mssql alias, schema, and table to query from
    mssql_alias = "mssql_db"
    mssql_schema = "dbo"
    mssql_table = "SF_CPQ_STG_Accounts"
    # set query
    mssql_query = f"""
    SELECT
        Name,
        Account_Number_External_ID__c,
        CASE
            WHEN Migrated_Record__c IN ('1', 'true', 'TRUE') THEN TRUE
            WHEN Migrated_Record__c IN ('0', 'false', 'FALSE') THEN FALSE
            ELSE NULL
        END AS Migrated_Record__c,
        CAST(AnnualRevenue AS INT) AS AnnualRevenue
    FROM {mssql_alias}.{mssql_schema}.{mssql_table}
    ORDER BY Account_Number_External_ID__c
    LIMIT 50;
    """
    mssql_accounts_df = duck_db.query_records_from_db(connection, mssql_query)

    #---------------------------------------------------------------------------
    # Step 3. transform mssql accounts to match format of sf accounts
    #---------------------------------------------------------------------------

    # make sure all fields are in same order in both data sets
    # make sure the data sets are sorted by the same columns
    mssql_accounts_df = mssql_accounts_df.sort_values(by="Account_Number_External_ID__c", ascending=False)
    sf_accounts_df = sf_accounts_df.sort_values(by="Account_Number_External_ID__c", ascending=False)
    # make sure both dataframe columns are of the same type
    # convert mssql column datatypes to be the same as salesforce datatypes

    mssql_accounts_df = mssql_accounts_df.astype(sf_accounts_df.dtypes)

    #---------------------------------------------------------------------------
    # Step 4. assert frame equal to validate records are migrated correctly
    #---------------------------------------------------------------------------

    # assert two data sets are equal
    assert_frame_equal(sf_accounts_df.reset_index(drop=True), mssql_accounts_df.reset_index(drop=True))

#-------------------------------------------------------------------------------
# Test 2. validate contacts migrated as expected
#-------------------------------------------------------------------------------

def test_migrated_contacts(setup_mssql_duckdb_connection):
    """
    Description: Assert the Source Contacts in mssql are correctly migrated to
                 the correlating Contacts in SF org.

                Step 1. Query and retrieve Contacts from SF org
                Step 2. Query Contact records from mssql that are in sf data set
                Step 3. transform mssql contacts to match format of sf contacts
                Step 4. assert frame equal to validate records are migrated correctly
    """

    #---------------------------------------------------------------------------
    # Step 1. Query and retrieve Contacts from SF org
    #---------------------------------------------------------------------------

    # set up connection for duckdb to interact with mssql
    connection = setup_mssql_duckdb_connection
    # set sf org to query contacts from
    sf_org = "RCA-testing"
    # set query of contacts with field to perform join on
    query = """SELECT
                Name,
                Account.Account_Number_External_ID__c,
                Phone,
                Department,
                Email,
                FirstName,
                Languages__c,
                LastName,
                Migrated_Record__c,
                Title
              FROM Contact
              WHERE Account.Account_Number_External_ID__c != NULL
              ORDER BY Account.Account_Number_External_ID__c"""
    # set output file for contacts currently in salesforce org
    contacts_output_file = "./CSV/TESTS/contacts_in_salesforce.csv"
    # set result format to csv
    result_format = "csv"
    # generate csv of contacts currently in salesforce
    sf_cli.query_salesforce_org(sf_org, query, result_format, output_file = contacts_output_file)
    # load query results from csv into dataframe for comparison
    sf_contacts_df = pd.read_csv(contacts_output_file)

    #---------------------------------------------------------------------------
    # Step 2. Query Contact records from mssql that are in sf data set
    #---------------------------------------------------------------------------

    # duck db query mssql records and only keep contacts that exist in sf contact csv
    # set mssql alias, schema, and table to query from
    mssql_alias = "mssql_db"
    mssql_schema = "dbo"
    mssql_table = "SF_CPQ_STG_Contacts"
    # set query
    mssql_query = f"""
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
        CAST(scsc.Name AS VARCHAR);
    """
    mssql_contacts_df = duck_db.query_records_from_db(connection, mssql_query)

    #---------------------------------------------------------------------------
    # Step 3. transform mssql accounts to match format of sf accounts
    #---------------------------------------------------------------------------

    mssql_contacts_df.rename(columns = {"Account_Number_External_ID__c" : "Account.Account_Number_External_ID__c"}, inplace = True) # rename account external Id
    mssql_contacts_df["Migrated_Record__c"] = mssql_contacts_df["Migrated_Record__c"].astype(bool) # change migrated record type from int to bool

    # make sure all fields are in same order in both data sets
    # make sure the data sets are sorted by the same columns
    mssql_contacts_df = mssql_contacts_df.sort_values(by=["Account.Account_Number_External_ID__c", "FirstName", "LastName"], ascending=False)
    sf_contacts_df = sf_contacts_df.sort_values(by=["Account.Account_Number_External_ID__c", "FirstName", "LastName"], ascending=False)
    # make sure both dataframe columns are of the same type
    # convert mssql column datatypes to be the same as salesforce datatypes
    mssql_contacts_df = mssql_contacts_df.astype(sf_contacts_df.dtypes)

    #---------------------------------------------------------------------------
    # Step 4. assert frame equal to validate records are migrated correctly
    #---------------------------------------------------------------------------

    # assert two data sets are equal
    assert_frame_equal(sf_contacts_df.reset_index(drop=True), mssql_contacts_df.reset_index(drop=True))

#-------------------------------------------------------------------------------
# Test 3. validate Opportunity migrated as expected
#-------------------------------------------------------------------------------

def test_migrated_opportunity(setup_mssql_duckdb_connection):
    """
    Description: Assert the Source Opportunity in mssql are correctly migrated to
                 the correlating Opportunity in SF org.

                Step 1. Query and retrieve Opportunity from SF org
                Step 2. Query Opportunity records from mssql that are in sf data set
                Step 3. transform mssql Opportunity to match format of sf Opportunity
                Step 4. assert frame equal to validate records are migrated correctly
    """

    #---------------------------------------------------------------------------
    # Step 1. Query and retrieve Opportunity from SF org
    #---------------------------------------------------------------------------

    # set up connection for duckdb to interact with mssql
    connection = setup_mssql_duckdb_connection
    # set sf org to query Opportunity from
    sf_org = "RCA-testing"
    # set query of opportunity with field to perform join on
    query = """SELECT
                 Account.Account_Number_External_ID__c,
                 Name,
                 Amount,
                 CloseDate,
                 Migrated_Record__c,
                 Opportunity_External_ID__c,
                 StageName
               FROM Opportunity
               WHERE Opportunity_External_ID__c != NULL
               AND Account.Account_Number_External_ID__c != NULL"""
    # set output file for opportunity currently in salesforce org
    opportunity_output_file = "./CSV/TESTS/opportunity_in_salesforce.csv"
    # set result format to csv
    result_format = "csv"
    # generate csv of opportunity currently in salesforce
    sf_cli.query_salesforce_org(sf_org, query, result_format, output_file = opportunity_output_file)
    # load query results from csv into dataframe for comparison
    sf_opportunity_df = pd.read_csv(opportunity_output_file)

    #---------------------------------------------------------------------------
    # Step 2. Query Opportunity records from mssql that are in sf data set
    #---------------------------------------------------------------------------

    # duck db query mssql records and only keep opportunity that exist in sf opportunity csv
    # set mssql alias, schema, and table to query from
    mssql_alias = "mssql_db"
    mssql_schema = "dbo"
    mssql_table = "SF_CPQ_STG_Accounts"
    # set query
    mssql_query = f"""
    SELECT
      scsa.Account_Number_External_ID__c,
      scso.Name,
      scso.Amount,
      scso.CloseDate,
      scso.Migrated_Record__c,
      scso.Opportunity_External_ID__c,
      scso.StageName
    FROM mssql_db.dbo.SF_CPQ_STG_Opportunitys scso
    INNER JOIN mssql_db.dbo.SF_CPQ_STG_Accounts scsa
    ON CAST(scso.AccountId AS VARCHAR) = CAST(scsa.Id AS VARCHAR)
    ORDER BY
    CAST(scsa.Account_Number_External_ID__c AS VARCHAR),
    CAST(scso.Opportunity_External_ID__c AS VARCHAR);
    """
    mssql_opportunity_df = duck_db.query_records_from_db(connection, mssql_query)

    #---------------------------------------------------------------------------
    # Step 3. transform mssql accounts to match format of sf opportunity
    #---------------------------------------------------------------------------

    print(mssql_opportunity_df.columns)
    print(mssql_opportunity_df.dtypes)
    print(len(mssql_opportunity_df))
    print(sf_opportunity_df.columns)
    print(sf_opportunity_df.dtypes)
    print(len(sf_opportunity_df))

    mssql_opportunity_df.rename(columns = {"Account_Number_External_ID__c" : "Account.Account_Number_External_ID__c"}, inplace = True) # rename account external Id
    mssql_opportunity_df["Migrated_Record__c"] = mssql_opportunity_df["Migrated_Record__c"].astype(bool) # change migrated record type from int to bool

    # make sure all fields are in same order in both data sets
    # make sure the data sets are sorted by the same columns
    mssql_opportunity_df = mssql_opportunity_df.sort_values(by=["Account.Account_Number_External_ID__c", "Opportunity_External_ID__c"], ascending=False)
    sf_opportunity_df = sf_opportunity_df.sort_values(by=["Account.Account_Number_External_ID__c", "Opportunity_External_ID__c"], ascending=False)
    # make sure both dataframe columns are of the same type
    # convert mssql column datatypes to be the same as salesforce datatypes
    mssql_opportunity_df = mssql_opportunity_df.astype(sf_opportunity_df.dtypes)

    #---------------------------------------------------------------------------
    # Step 4. assert frame equal to validate records are migrated correctly
    #---------------------------------------------------------------------------

    # assert two data sets are equal
    assert_frame_equal(sf_opportunity_df.reset_index(drop=True), mssql_opportunity_df.reset_index(drop=True))

#-------------------------------------------------------------------------------
# Test 3. validate Quote migrated as expected
#-------------------------------------------------------------------------------

def test_migrated_quote(setup_mssql_duckdb_connection):
    """
    Description: Assert the Source Opportunity in mssql are correctly migrated to
                 the correlating Opportunity in SF org.

                Step 1. Query and retrieve Opportunity from SF org
                Step 2. Query Opportunity records from mssql that are in sf data set
                Step 3. transform mssql Opportunity to match format of sf Opportunity
                Step 4. assert frame equal to validate records are migrated correctly
    """

    #---------------------------------------------------------------------------
    # Step 1. Query and retrieve Opportunity from SF org
    #---------------------------------------------------------------------------

    # set up connection for duckdb to interact with mssql
    connection = setup_mssql_duckdb_connection
    # set sf org to query Opportunity from
    sf_org = "RCA-testing"
    # set query of quote with field to perform join on
    query = """SELECT
                    QuoteAccount.Account_Number_External_ID__c,
                    Migrated_Record__c,
                    Quote_External_ID__c,
                    Name,
                    StartDate,
                    Status,
                    Quote_Lines__c
                  FROM Quote
                  WHERE Quote_External_ID__c != NULL
                  AND QuoteAccount.Account_Number_External_ID__c != NULL"""
    # set output file for quote currently in salesforce org
    quote_output_file = "./CSV/TESTS/quote_in_salesforce.csv"
    # set result format to csv
    result_format = "csv"
    # generate csv of quote currently in salesforce
    sf_cli.query_salesforce_org(sf_org, query, result_format, output_file = quote_output_file)
    # load query results from csv into dataframe for comparison
    sf_quote_df = pd.read_csv(quote_output_file)

    #---------------------------------------------------------------------------
    # Step 2. Query Opportunity records from mssql that are in sf data set
    #---------------------------------------------------------------------------

    # duck db query mssql records and only keep quote that exist in sf quote csv
    # set mssql alias, schema, and table to query from
    mssql_alias = "mssql_db"
    mssql_schema = "dbo"
    mssql_table = "SF_CPQ_STG_Accounts"
    # set query
    mssql_query = f"""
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
        CAST(scsq.Quote_External_ID__c AS VARCHAR(255));
    """
    mssql_quote_df = duck_db.query_records_from_db(connection, mssql_query)

    #---------------------------------------------------------------------------
    # Step 3. transform mssql accounts to match format of sf quote
    #---------------------------------------------------------------------------

    print(mssql_quote_df.columns)
    print(mssql_quote_df.dtypes)
    print(len(mssql_quote_df))
    print(sf_quote_df.columns)
    print(sf_quote_df.dtypes)
    print(len(sf_quote_df))

    mssql_quote_df.rename(columns = {"Account_Number_External_ID__c" : "QuoteAccount.Account_Number_External_ID__c"}, inplace = True) # rename account external Id
    mssql_quote_df["Migrated_Record__c"] = mssql_quote_df["Migrated_Record__c"].astype(bool) # change migrated record type from int to bool

    # make sure all fields are in same order in both data sets
    # make sure the data sets are sorted by the same columns
    mssql_quote_df = mssql_quote_df.sort_values(by=["QuoteAccount.Account_Number_External_ID__c", "Quote_External_ID__c"], ascending=False)
    sf_quote_df = sf_quote_df.sort_values(by=["QuoteAccount.Account_Number_External_ID__c", "Quote_External_ID__c"], ascending=False)
    # make sure both dataframe columns are of the same type
    # convert mssql column datatypes to be the same as salesforce datatypes
    mssql_quote_df = mssql_quote_df.astype(sf_quote_df.dtypes)

    #---------------------------------------------------------------------------
    # Step 4. assert frame equal to validate records are migrated correctly
    #---------------------------------------------------------------------------

    # assert two data sets are equal
    assert_frame_equal(sf_quote_df.reset_index(drop=True), mssql_quote_df.reset_index(drop=True))
