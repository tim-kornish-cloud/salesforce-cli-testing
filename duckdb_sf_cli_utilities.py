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
                - upload_csv_to_sf_cli
                - retrieve_job_results
            DuckDB_Utility
                - establish_duck_db_connection
                - query_records_from_db
                - execute_dml_query
                - register_dataframe
                - check_if_table_exists
                - trucate_table_in_db
                - confirm_continue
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
# set up for staging batch files
from pathlib import Path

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
        command = [
            "sf",
            "org",
            "login",
            "web",
            "--alias",
            f"{org_alias}"
        ]

        # Execute the command
        log.info(f"[Establishing connection to sf cli with org: {org_alias}]")
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
        )
        # Check if the command succeeded
        if result.returncode == 0:
          log.info("[Command succeeded]")
        else:
          log.exception(f"[Command failed: {result.stderr or result.stdout}]")

    def query_salesforce_org(self, org, query, result_format, *, output_file = None, return_result = False):
        """
            Description: Upload a query string to retrieve records from salesforce through csv.
                         Set a result format and output file for where to store the results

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
        log.info(f"[Querying records from org: {org}]")
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
        )
        log.info(f"[Completed querying records from org: {org}]")

        # Check if the command succeeded
        if result.returncode == 0:
          log.info("[Command succeeded]")
        else:
          log.exception(f"[Command failed: {result.stderr or result.stdout}]")

        if return_result:
            log.info(f"[Returning result]")
            return result

    def upload_csv_to_sf_cli(self, org, dml, filename, record_type, wait_time):
        """
            Description: upload a csv through the sf cli using the following operations:
                         import, update, delete
            Parameters:
                         org            - string, salesforce org alias created when logging in through sf cli
                         dml            - string, options: 'import', 'update', 'delete'
                         filename       - string, csv filename path
                         record_type    - string, sObject type
                         wait_time      - string/int, number of minutes to wait for job to be executed before job id
            Return:
                         job_id         - string, 18 character string of apex job Id
        """
        if dml not in ('import', 'update', 'delete'):
            raise ValueError(f'Unsupported DML: {dml}. dml must be one of: import, update, delete.')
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
          if dml in ['import', 'update']:
              job_id = response['result']['jobId']
          if dml in ['delete']:
              job_id = response['result']['jobInfo']['id']
        else:
          log.exception(f"[Command failed: {result.stderr or result.stdout}]")
          # get job id from sf cli update job
          response = json.loads(result.stdout)
          job_id = response['data']['jobId']
        return job_id

    def retrieve_job_results(self, org, job_id):
        """
            Description: Upload a job_id through the sf cli to retrieve the success and failure results of a batch job.
            Parameters:
                         org                    - string, salesforce alias used by sf cli
                         job_id                 - string, 18 character apex job id
            Return:
                         success/failure files  - Tuple of strings, holding both file pathes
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
        log.info(f"[Retrieving job results for job: {job_id}]")
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
        )
        log.info(f"[Retrieved job results for job: {job_id}]")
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

    def upload_large_dataset(self, df, org, dml, record_type, wait_time, batch_size):
        """
            Description: Split a data set into multiple batches based on batch_size.
                         Load data set into pandas dataframe,
                         split into multiple dataframes and generate load csv
                         store csv names in list
                         loop through csv_name_list and upload each individually,
                         get job Id for each batch and save into job_id_list
                         loop through job_id_list and retrieve results for each,
                         use duck db to union all success and union all failure Files
                         output union SQL to dataframe, and upload results to reporting tables


            Parameters:
                         df
                         org
                         dml
                         filename
                         record_type
                         wait_time
                         batch_size
            Return:
                         success/failure files  - Tuple of strings, holding both file pathes
        """
        def chunk_dataframe(df, chunk_size):
            for i in range(0, len(df), chunk_size):
                yield df.iloc[i : i + chunk_size]

        batches_folder_file_prefix = "./CSV/BATCHES/batch_"
        batch_files = []
        log.info(f"[Split dataset into batches with batch size: {batch_size}.]")
        # Iterate directly over the chunks
        for index, chunk in enumerate(chunk_dataframe(df, batch_size)):
            chunk.to_csv(f"{batches_folder_file_prefix}{index}.csv", index=False)
            batch_files.append(f"{batches_folder_file_prefix}{index}.csv")
        # iterate through batches and generate list of job ids after uploading each batch
        job_ids = []
        log.info(f"[Upload batches 1 by 1 and retrieve job ids.]")
        for batch in batch_files:
            job_id = self.upload_csv_to_sf_cli(org, dml, batch, record_type, wait_time)
            job_ids.append(job_id)
        # iterate through list of job ids and retrieve results for each
        success_files = []
        fallout_files = []
        log.info(f"[Retrieve results of batches 1 by 1 using job ids.]")
        for job_id in job_ids:
            success_file, fallout_file = self.retrieve_job_results(org, job_id)
            if Path(success_file).is_file() and os.path.getsize(success_file) > 2:
                success_files.append(success_file)
            if Path(fallout_file).is_file() and os.path.getsize(fallout_file) > 2:
                fallout_files.append(fallout_file)
        print(success_files)
        print(fallout_files)
        log.info(f"[Generate a dataframe for both success and fallout from upload.]")
        # convert list of csvs into a success and fallout dataframe
        success_df = pd.concat((pd.read_csv(file) for file in success_files), ignore_index = True)
        fallout_df = pd.concat((pd.read_csv(file) for file in fallout_files), ignore_index = True)
        # loop through success and fallout file list and purge from directory
        log.info(f"[Purge success and fallout files from current directory.]")
        for file in success_files:
            os.remove(file)
        for file in fallout_files:
            os.remove(file)
        log.info(f"[Return success adn fallout dataframes.]")
        # return success and fallout dataframes
        return success_df, fallout_df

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
            Description: Query records from mssql connection and return a pandas dataframe.
                         Primarily used for SELECT statements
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
            Description: perform SQL statment to INSERT, UDPATE, or DELETE records in MSSQL table
                         Use query_records_from_db for SELECT statements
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
            Description: Register a pandas dataframe in case duckdb cannot see it due to scope mismatch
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
            Description: Execute query to truncate a table purging records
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
            Description: Use to request permission to continue to next step in script.
                         Currently used when determining which reporting tables to purge.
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
