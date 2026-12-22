"""
Author: Timothy Kornish
CreatedDate: December 21, 2026
Description: Test config for initializing a duckdb connection to mssql
"""

from duckdb_sf_cli_utilities import DuckDB_Utility
import os
from dotenv import load_dotenv
import pytest

duck_db = DuckDB_Utility()

@pytest.fixture(scope = "session")
def setup_mssql_duckdb_connection():

    # Loads variables from .env into the environment
    load_dotenv()
    # set up env variables as script variables
    mssql_server = os.getenv("MSSQL_SERVER")
    mssql_database = os.getenv("MSSQL_RCA_DATABASE")
    mssql_trusted_connection = os.getenv("MSSQL_TRUSTED_CONNECTION")
    mssql_schema = 'dbo'
    mssql_table = "SF_CPQ_STG_Accounts"
    mssql_alias = "mssql_db"

    # set up duck db connection to mssql
    connection = duck_db.establish_mssql_duck_db_connection(mssql_server, mssql_database, mssql_trusted_connection, mssql_alias)

    yield connection
