# Data Migration from MSSQL DB to Salesforce through SF CLI

## File naming conventions

1. Files should start with a four digit code
  - start with 0: these are for sf cli setup and staging records to MSSQL
  - start with 1: these are for insert/update migration scripts pushing data into Salesforce
  - start with 2: these are for delete scripts to backout data from Salesforce
  - start with 3: these are for purging data from reporting tables in MSSQL db tables
2. New Scripts should increment with a step size = 10. This allows us to create intermediate scripts later in the project while retaining numerical order of the scripts to process.
  - Example:
    - 1010_insert_accounts
    - 1020_insert_contacts
    - 1030_insert_opportunities
    - Then later in the project realize we need to add an update step to contacts. Call the contact update step: 1025_update_contacts.

## Python and requirements setup

Python version = 3.12
python packages listed in requirements.txt

windows: python -m pip install -r requirements.txt
mac os: python3 -m pip install -r requirements.txt

## Data Validation test:

Tests are held in the folder /tests
1. conftest.py - holds test session functions to be run in all tests
2. test_migrated_records_into_sf.py holds individual record upload data validation tests
