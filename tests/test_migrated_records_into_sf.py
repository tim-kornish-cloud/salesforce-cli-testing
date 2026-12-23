"""
Author: Timothy Kornish
CreatedDate: December 21, 2026
Description: setup data validation tests to confirm the migrated data is
             uploaded as expected and not errors other than what is
             established on the reporting tables in mssql.

             Test 1. Test migrated accounts
"""

from duckdb_sf_cli_utilities import SF_CLI_Utility, DuckDB_Utility
import pandas as pd
from pandas.testing import assert_frame_equal
import pytest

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
              WHERE Migrated_Record__c = True
              ORDER BY Account_Number_External_ID__c"""
    # set output file for accounts currently in salesforce org
    accounts_output_file = "./CSV/OUTPUTS/accounts_in_salesforce.csv"
    # set result format to csv
    result_format = "csv"
    # generate csv of accounts currently in salesforce
    sf_cli.query_salesforce_org(sf_org, query, result_format, output_file = accounts_output_file)
    # load query results from csv into dataframe for comparison
    sf_accounts_df = pd.read_csv("./CSV/OUTPUTS/accounts_in_salesforce.csv")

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
