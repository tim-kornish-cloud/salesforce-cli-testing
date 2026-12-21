"""
Author: Timothy Kornish
CreatedDate: December 21, 2026
Description: setup data validation tests to confirm the migrated data is
             uploaded as expected and not errors other than what is
             established on the reporting tables in mssql.

             Test 1. Test migrated accounts
"""

#-----------
# Test 1.
#-----------

def test_migrated_accounts(setup_mssql_duckdb_connection):
    """
    Description: Assert the Source accounts in mssql are correctly migrated to
                 the correlating accounts in SF org.

                Step 1. Query and retrieve Accounts from SF org
                Step 2. Query Account records from mssql that are in sf data set
                Step 3. transform mssql accounts to match format of sf accounts
                Step 4. assert frame equal to validate records are migrated correctly
    """
    # set up connection for duckdb to interact with mssql
    connection = setup_mssql_duckdb_connection
    # set sf org to query accounts from
    sf_org = "RCA-testing"

    # sf cli query accounts where Migrated_Record__c = True
    # result put into csv
    # duck db query mssql records and only keep accounts that exist in sf account csv
    # make sure all fields are in same order in both data sets
    # make sure both dataframe columns are of the same type
    # assert frames are equal


    # asset two data sets are equal
    # assert_frame_equal(sf_accounts_df.reset_index(drop=True), mssql_account_df.reset_index(drop=True))
