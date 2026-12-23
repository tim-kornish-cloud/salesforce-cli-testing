"""
Author: Timothy Kornish
Created Date: December 21, 2026
Description:
             Step 1. Set up connection to mssql.
             Step 2. Choose which reporting tables to purge:
                     insert, update, and delete tables for accounts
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
#-------------------------------------------------------------------------------
# Step 1. set up connection to mssql.
#-------------------------------------------------------------------------------

# set up env variables as script variables
mssql_server = os.getenv("MSSQL_SERVER")
mssql_database = os.getenv("MSSQL_RCA_DATABASE")
mssql_trusted_connection = os.getenv("MSSQL_TRUSTED_CONNECTION")
mssql_schema = 'dbo'
mssql_table = "SF_CPQ_STG_Accounts"
mssql_alias = "mssql_db"

# set up duck db connection to mssql
connection = duck_db.establish_mssql_duck_db_connection(mssql_server, mssql_database, mssql_trusted_connection, mssql_alias)

#-------------------------------------------------------------------------------
# Step 2. Choose which reporting tables to purge:
#         insert, update, and delete tables for accounts
#-------------------------------------------------------------------------------

# stop script and request input whether to purge insert reporting scripts
purge_insert_records = duck_db.confirm_continue("Purge all insert reporting tables (y/n): ")

if purge_insert_records:
    # purge account reporting tables in mssql
    tables_to_purge = ["rus_1010_inserted_accounts", "ruf_1010_inserted_accounts", "plr_1010_accounts_already_loaded", "plr_1010_accounts_to_insert"]

    for table in tables_to_purge:
        duck_db.truncate_table_in_db(connection, mssql_alias, mssql_schema, table)


# stop script and request input whether to purge update reporting scripts
purge_update_records = duck_db.confirm_continue("Purge all update reporting tables (y/n): ")

if purge_update_records:
    tables_to_purge = ["plr_1020_accounts_to_update", "ruf_1020_updated_accounts", "rus_1020_updated_accounts"]
    for table in tables_to_purge:
        duck_db.truncate_table_in_db(connection, mssql_alias, mssql_schema, table)

# stop script and request input whether to purge update reporting scripts
purge_delete_records = duck_db.confirm_continue("Purge all delete reporting tables (y/n): ")

if purge_delete_records:
    tables_to_purge = ["plr_2010_accounts_to_delete", "ruf_2010_deleted_accounts","rus_2010_deleted_accounts"]
    for table in tables_to_purge:
        duck_db.truncate_table_in_db(connection, mssql_alias, mssql_schema, table)
