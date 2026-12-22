"""
Author: Timothy Kornish
Created Date: December 22, 2026
Description:
             Step 1. Initialize a sf cli connection to a new salesforce org
"""
# pull in utility classes to use duckdb
from duckdb_sf_cli_utilities import SF_CLI_Utility
# used to pull .env variables into script for login
import os
from dotenv import load_dotenv
# used to track timings of steps in script
import logging as log
import coloredlogs

# create instance of sf cli utility class
sf_cli = SF_CLI_Utility()

# initialize the console logging to aid in time estimate of execution scripts
coloredlogs.install()

#-------------------------------------------------------------------------------
# Step 1. set up connection to mssql.
#-------------------------------------------------------------------------------

# set org alias name to establish with sf cli
org_alias = "usage-management"
sf_cli.add_org_to_sf_cli_list(org_alias)
