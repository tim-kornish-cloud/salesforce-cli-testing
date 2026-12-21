"""
Author: Timothy Kornish
CreatedDate: December 21, 2026
Description: Test config for initializing a duckdb connection to mssql
"""

import duckdb
import os
from dotenv import load_dotenv

@pytest.fixture(scope = "session")
def setup_mssql_duckdb_connection():

    # Loads variables from .env into the environment
    load_dotenv()
    # establish duck db connection
    connection = duckdb.connect()
    # set up env variables as script variables
    mssql_server = os.getenv("MSSQL_SERVER")
    mssql_database = os.getenv("MSSQL_RCA_DATABASE")
    mssql_trusted_connection = os.getenv("MSSQL_TRUSTED_CONNECTION")
    mssql_table = "SF_CPQ_STG_Accounts"

    log.info(f"[Initialize duckdb connection with mssql db: {mssql_database}]")
    # install mssql to duck db from community
    # Ensure "FROM community" is explicitly included
    connection.sql("FORCE INSTALL mssql FROM community; LOAD mssql;")
    # attach mssql to duckdb
    connection.sql(f"ATTACH 'Server={mssql_server};Database={mssql_database};Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes' AS mssql_db (TYPE mssql);")

    yield connection
