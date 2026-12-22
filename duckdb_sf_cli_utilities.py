"""
Author: Timothy Kornish
CreatedDate: December 21, 2026
Description:
             Utilities class for duckdb to interact with csv, dataframe and sql db data
             in addition to processing data through salesforce cli.

             Class & Functions:
             SF_CLI_Utility:
                - add_org_to_sf_cli_list
                - query_salesforce_org
                - insert_records_to_sf
                - update_records_in_sf
                - delete_records_from_sf
            DuckDB_Utility
                - establish_duck_db_connection
                - query_records_from_db
                - register_dataframe
                - check_if_table_exists
                - trucate_table_in_db
                - upload_entire_dataset_to_db
                - upload_dataset_delta_to_db
"""

# used to interact with mssql db
import duckdb
# used to to process duckdb query results into csv
import pandas as pd
# used to upload csv records into sf through sf cli
import subprocess
# used to track timings of steps in script
import logging as log
import coloredlogs
# used to check if filepath for job result csv exists before moving data to
# appropriate folder and uploading results back to mssql
# used to pull .env variables into script for login
import os
from dotenv import load_dotenv
# use json to parse stdout from cli operations
import json
# use sys to exit script if fatal error in process
import sys

# initialize the console logging to aid in time estimate of execution scripts
coloredlogs.install()

class SF_CLI_Utility():
    def __init__(self):
        # default constructor
        # nothing here
        pass
    def add_org_to_sf_cli_list(self, org_alias):
        """
            Description: Log into sf org to enable sf cli to interact with salesforce org
                         EXAMPLE: sf org login web --alias trailhead-org
            Parameters:
                        org_alias - string, name to use assign a salesforce org when using sf cli
            Return:
                        None, no return, just create an entry in sf cli org list
        """
        pass

    def query_salesforce_org(self, org, query, result_format, *, output_file = None, return_result = False):
        """
            Description:

            Parameters:
                        org                     - string, sf org alias name
                        query                   - string, Select query against salesforce org
                        result_format           - string, json or csv
                        output_file             - string, Defualt to None for no output file: name of file to output results to
                        return_result           - bool, default to False, leave as false when writing to file
                                                        set to True to get data if result format is json
                                                        NOTE: set to true with result_format = csv at own risk, not currently tested
            Return:
                        return_result = False: - None
                        return_result = True:  - Only use when result_format is set to json,
                                                  not tested as result_format = csv yet
        """
        if output_file is not None:
            command = [
                "sf",
                "data",
                "query",
                "--query", f"{query}",
                "--target-org", f"{org}",
                "--result-format", f"{result_format}",
                "--output-file", f"{output_file}"
            ]
        else:
            command = [
                "sf",
                "data",
                "query",
                "--query", f"{query}",
                "--target-org", f"{org}",
                "--result-format", f"{result_format}"
            ]

        # Execute the command
        log.info(f"[Querying Accounts records from org: {org}]")
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
        )
        log.info(f"[Completed querying Accounts records from org: {org}]")

        # Check if the command succeeded
        if result.returncode == 0:
          log.info("[Command succeeded]")
        else:
          log.exception(f"[Command failed: {result.stderr or result.stdout}]")

        if return_result:
            log.info(f"[Returning result]")
            return result

    def insert_records_to_sf(self, org, filename, record_type, wait_time):
        """
            Description
            Parameters:
            Return:
        """
        # set up list of commands to execute with sf cli
        command = [
            "sf",
            "data",
            "import",
            "bulk",
            "--file", f"{filename}",
            "--sobject", f"{record_type}",
            "--target-org", f"{org}",
            "--wait", f"{wait_time}",
            "--json"
        ]
        # Execute the command
        log.info(f"[Executing sf cli command on org: {org}, Upload new Accounts]")
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
        )
        log.info(f"[Completed sf cli command on org: {org}, Upload new Accounts]")

        # Check if the command succeeded
        if result.returncode == 0:
          log.info("[Upload succeeded]")
          response = json.loads(result.stdout)
          job_id = response['result']['jobId']
        else:
          log.exception(f"[Upload contains error: {result.stderr or result.stdout}]")
          response = json.loads(result.stdout)
          job_id = response['data']['jobId']
        return job_id

    def update_records_in_sf(self, org, filename, record_type, wait_time):
        """
            Description
            Parameters:
            Return:
        """
        # set up list of commands to execute with sf cli
        command = [
            "sf",
            "data",
            "update",
            "bulk",
            "--file", f"{filename}",
            "--sobject", f"{record_type}",
            "--target-org", f"{org}",
            "--wait", f"{wait_time}",
            "--json"
        ]

        # Execute the command
        log.info(f"[Executing update of Accounts sf cli command on org: {org}]")
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
        )
        log.info(f"[Completed update of Accounts sf cli command on org: {org}]")

        # Check if the command succeeded
        if result.returncode == 0:
          log.info(f"[Command succeeded: {result.stdout}]")
          # get job id from sf cli update job
          response = json.loads(result.stdout)
          job_id = response['result']['jobId']
        else:
          log.exception(f"[Command failed: {result.stderr or result.stdout}]")
          # get job id from sf cli update job
          response = json.loads(result.stdout)
          job_id = response['data']['jobId']
        return job_id

    def delete_records_from_sf(self, org, filename, record_type, wait_time):
        """
            Description
            Parameters:
            Return:
        """
        # set up list of commands to execute with sf cli
        command = [
            "sf",
            "data",
            "delete",
            "bulk",
            "--file", f"{filename}",
            "--sobject", f"{record_type}",
            "--target-org", f"{org}",
            "--wait", f"{wait_time}",
            "--json"
        ]

        # Execute the command
        log.info(f"[Executing delete of Accounts sf cli command on org: {org}]")
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
        )
        log.info(f"[Completed delete of Accounts sf cli command on org: {org}]")

        # Check if the command succeeded
        if result.returncode == 0:
          log.info(f"[Command succeeded: {result.stdout}]")
          # get job id from sf cli update job
          response = json.loads(result.stdout)
          job_id = response['result']['jobId']
        else:
          log.exception(f"[Command failed: {result.stderr or result.stdout}]")
          # get job id from sf cli update job
          response = json.loads(result.stdout)
          job_id = response['data']['jobId']
        return job_id

    def upload_csv_to_sf_cli(self, org, dml, filename, record_type, wait_time):
        """
            Description:
            Parameters:
            Return:
        """
        # set up list of commands to execute with sf cli
        command = [
            "sf",
            "data",
            f"{dml}",
            "bulk",
            "--file", f"{filename}",
            "--sobject", f"{record_type}",
            "--target-org", f"{org}",
            "--wait", f"{wait_time}",
            "--json"
        ]

        # Execute the command
        log.info(f"[Executing {dml} of Accounts sf cli command on org: {org}]")
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
        )
        log.info(f"[Completed {dml} of Accounts sf cli command on org: {org}]")

        # Check if the command succeeded
        if result.returncode == 0:
          log.info(f"[Command succeeded: {result.stdout}]")
          # get job id from sf cli update job
          response = json.loads(result.stdout)
          job_id = response['result']['jobId']
        else:
          log.exception(f"[Command failed: {result.stderr or result.stdout}]")
          # get job id from sf cli update job
          response = json.loads(result.stdout)
          job_id = response['data']['jobId']
        return job_id

    def retrieve_job_results(self, org, job_id):
        """
            Description
            Parameters:
            Return:
        """
        command = [
              "sf",
              "data",
              "bulk",
              "results",
              "--job-id", f"{job_id}",
              "--target-org", f"{org}",
              "--json",
        ]
        log.info(f"[Retrieving job results for insert on job: {job_id}]")
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
        )
        log.info(f"[Retrieved job results for insert on job: {job_id}]")
        # check if job retrieval worked
        if result.returncode == 0:
          log.info("[Job results retrieval succeeded]")
        else:
          log.exception(f"[Job results retrieval contains error: {result.stderr or result.stdout}]")

        # dump results into json formatted dict
        response = json.loads(result.stdout)
        # get results of job
        result_data = response.get("result", {})
        # SF CLI typically returns file paths or filenames in 'result'
        success_file = result_data.get("successFilePath") or f"{job_id}_success.csv"
        failed_file = result_data.get("failedFilePath") or f"{job_id}_failed.csv"
        # return both success and failed file as tuple
        return success_file, failed_file

class DuckDB_Utility():
    def __init__(self):
        # default constructor
        # nothing here
        pass
    def establish_mssql_duck_db_connection(self, server, database, trusted_connection, alias):
        """
            Description: Establish connection between duckdb package and mssql database, this currently only uses a trusted connection.
                         TODO: Add username/password connection process.
                               Schema to connect with will be assumed as dbo. add other options in future.
            Parameters:
                         server             - string, server name to connect to
                         database           - string, database name to connect to
                         trusted_connection - string, yes/no
                         alias              - string, name of mssql db used when querying records in duckdb
            Return:
                        connection          - duckdb connection to execute sql queries with.
        """
        log.info(f"[Initialize duckdb connection with mssql db: {database}]")
        # establish duck db connection
        connection = duckdb.connect()
        # install mssql to duck db from community
        # Ensure "FROM community" is explicitly included
        connection.sql("FORCE INSTALL mssql FROM community; LOAD mssql;")
        # attach mssql to duckdb
        connection.sql(f"ATTACH 'Server={server};Database={database};Trusted_Connection={trusted_connection};Encrypt=yes;TrustServerCertificate=yes' AS {alias} (TYPE mssql);")
        log.info(f"[returning duck db connection with alias: {alias}]")
        return connection

    def query_records_from_db(self, connection, query):
        """
            Description: Query records from mssql connection and return a pandas dataframe
            Parameters:
                         connection - duckdb connection
                         query      - string, query to perform against mssql db
            Return:
                         df         - pandas dataframe
        """
        log.info(f"[Executing query: {query}]")
        return connection.sql(query).df()

    def execute_dml_query(self, connection, query):
        """
            Description:
            Parameters:
                         connection - duckdb connection
                         query      - string, query to perform against mssql db
            Return:
                         None
        """
        log.info(f"[Executing dml query: {query}]")
        connection.execute(query)
        log.info(f"[Completed dml query]")

    def register_dataframe(self, connection, df, df_name):
        """
            Description: Query records from mssql connection and return a pandas dataframe
            Parameters:
                         connection - duckdb connection
                         df         - pandas dataframe, df to be registered
                         df_name    - string, name to register df
            Return:
                         None
        """
        log.info(f"[Registering dataframe: {df_name}]")
        connection.register(df_name, df)

    def check_if_table_exists(self, connection, db, schema, table):
        """
            Description: query database to see if a table exists or not
            Parameters:
                        connection  - duck db connection
                        db          - string, db alias
                        schema      - string, default to dbo
                        table       - string, table name to check if exists in db and schema
            Return:
                        bool
        """
        log.info(f"[Check if table already exists: {db}.{schema}.{table}]")
        return connection.execute(f"""
            SELECT COUNT(*)
            FROM mssql_scan('{db}', '
            SELECT 1
            FROM sys.tables t
            JOIN sys.schemas s ON t.schema_id = s.schema_id
            WHERE s.name = ''{schema}'' AND t.name = ''{table}''
        ')
        """).fetchone()[0] > 0

    def truncate_table_in_db(self, connection, db, schema, table):
        """
            Description: Execute query to truncate a table
            Parameters:
                    connection  - duck db connection
                    db          - string, db name
                    schema      - string, schema name
                    table       - string, table name
            Return:
                    None
        """
        log.info(f"[Purging records from mssql table: {db}.{schema}.{table}]")
        connection.execute(f"""
            TRUNCATE TABLE {db}.{schema}.{table}
        """)
        log.info(f"[Completed purging records from mssql table: {db}.{schema}.{table}]")

    def confirm_continue(self, prompt="Do you want to continue? (y/n): "):
        """
            Description: use to request permission to purge tables
            Parameters:
                    prompt - string, question for prompt on which tables to purge: insert, update, delete
            Return:
                    None
        """
        while True:
            choice = input(prompt).strip().lower()
            if choice in ("y", "yes"):
                log.info(f"[Entered: {choice}, continuing to purge of tables]")
                return True
            elif choice in ("n", "no"):
                log.info(f"[Entered: {choice}, will not purge tables]")
                return False
            else:
                log.info("Invalid input. Please enter 'y' or 'n'.")
