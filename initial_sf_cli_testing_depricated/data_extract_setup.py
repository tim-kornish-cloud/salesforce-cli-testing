"""
Author: Timothy Kornish
CreatedDate: December 28, 2026
Description: setup data extraction from salesforce for data validation tests
             to use when comparing migrated records from source.
"""

from duckdb_sf_cli_utilities import SF_CLI_Utility, DuckDB_Utility
import pandas as pd
import pytest
from pathlib import Path
from dotenv import load_dotenv
import os
import sys

# create instance of sf cli utility class
sf_cli = SF_CLI_Utility()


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
