## test_migrated_records_into_sf.py
This script holds test functions to validate the data migrated from the staging MSSQL into Salesforce Objects.
These tests verify the following:
 - the data type of each field
 - the data value in each field per object type
 - The number of records migrated into each object type

The script holds 11 functions for verifying:
- Accounts  
  - test_migrated_accounts
- Contacts
  - test_migrated_contacts
- Opportunities
  - test_migrated_opportunities


### pytest commands
  - python -m pytest tests/test_migrated_records_into_sf.py -v
  - python -m pytest tests/test_migrated_records_into_sf.py -v -p no:warnings
  - python -m pytest tests/test_migrated_records_into_sf.py::test_migrated_accounts -v -p no:warning
  - python -m pytest tests/test_migrated_records_into_sf.py::test_migrated_accounts -v -p no:warning -rP
  - python -m pytest tests/ -v
  - python -m pytest tests/
