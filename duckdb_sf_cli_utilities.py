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
# set up multithreading
import concurrent.futures
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections.abc import Iterator, Sequence
from typing import Literal, Any
import re

# initialize the console logging to aid in time estimate of execution scripts
coloredlogs.install()

class SF_CLI_Utility():
    def __init__(self) -> None:
        # default constructor
        # nothing here
        pass

    def add_org_to_sf_cli_list(self, org_alias: str) -> None:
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

    def query_salesforce_org(
        self,
        org: str,
        query: str,
        result_format: Literal["json", "csv"],
        *,
        output_file: str | None = None,
        return_result: bool = False,
    ) -> subprocess.CompletedProcess[str] | None:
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
        query = re.sub(r'[\r\n]+', ' ', query).strip()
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

    def upload_csv_to_sf_cli(
        self,
        org: str,
        dml: Literal["import", "update", "delete"],
        filename: str,
        record_type: str,
        wait_time: str | int,
    ) -> str:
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

    def retrieve_job_results(self, org: str, job_id: str) -> tuple[str, str]:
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

    def upload_large_dataset(
        self,
        df: pd.DataFrame,
        org: str,
        dml: Literal["import", "update", "delete"],
        record_type: str,
        *,
        wait_time: str | int = 10,
        batch_size: int = 10,
        use_multithreading: bool = False,
        max_workers: int = 5,
        cleanup_batches: bool = False,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        """
        Description: Split a DataFrame into CSV batches, upload them to Salesforce via CLI
                     (sequentially or with ThreadPoolExecutor), retrieve job results, and
                     return aggregated (success_df, fallout_df).
        Parameters:
                     df                     - dataframe of records to upload through sf cli
                     org                    - string, org alias
                     dml                    - string, options: import, update, delete
                     record_type            - string, sObject
                     wait_time              - string/int, number of minutes to wait for job to finish
                     batch_size             - int, number of records per batch
                     use_multithreading     - bool, load batches 1 by 1, or with multiple threads
                     max_workers            - int, number of threads to use with multithreading
                     cleanup_batches        - bool, clean up temporary files after executing jobs
        return
                     Dataframes             - tuple, aggregated (success_df, fallout_df)
        """
        def _chunk_dataframe(dataframe: pd.DataFrame, chunk_size: int) -> Iterator[pd.DataFrame]:
            for i in range(0, len(dataframe), chunk_size):
                yield dataframe.iloc[i : i + chunk_size]

        def _concat_csvs(files: list[str]) -> pd.DataFrame:
            if not files:
                return pd.DataFrame()
            return pd.concat((pd.read_csv(file) for file in files), ignore_index=True)

        def _collect_result_files(results: list[tuple[str, str]]) -> tuple[list[str], list[str]]:
            success_files = []
            fallout_files = []
            for success_file, fallout_file in results:
                if success_file and Path(success_file).is_file() and os.path.getsize(success_file) > 2:
                    success_files.append(success_file)
                if fallout_file and Path(fallout_file).is_file() and os.path.getsize(fallout_file) > 2:
                    fallout_files.append(fallout_file)
            return success_files, fallout_files

        batches_folder = Path("./CSV/BATCHES")
        batches_folder.mkdir(parents=True, exist_ok=True)
        batch_prefix = batches_folder / "batch_"

        batch_files = []
        log.info(f"[Split dataset into batches with batch size: {batch_size}.]")
        for index, chunk in enumerate(_chunk_dataframe(df, batch_size)):
            batch_path = str(batch_prefix) + f"{index}.csv"
            chunk.to_csv(batch_path, index=False)
            batch_files.append(batch_path)

        if not batch_files:
            return pd.DataFrame(), pd.DataFrame()

        raw_results = []

        if not use_multithreading:
            # 1. Upload sequentially
            job_ids = []
            log.info("[Upload batches 1 by 1 and retrieve job ids.]")
            for batch in batch_files:
                job_id = self.upload_csv_to_sf_cli(org, dml, batch, record_type, wait_time)
                job_ids.append(job_id)

            # 2. Retrieve results sequentially
            log.info("[Retrieve results of batches 1 by 1 using job ids.]")
            for job_id in job_ids:
                raw_results.append(self.retrieve_job_results(org, job_id))
        else:
            workers = max(1, min(max_workers, len(batch_files)))

            # 1. Upload batches concurrently (keep index so job order stays deterministic)
            log.info(f"[Upload {len(batch_files)} batches with up to {workers} threads.]")
            indexed_jobs = {}
            with ThreadPoolExecutor(max_workers=workers) as executor:
                future_to_idx = {
                    executor.submit(
                        self.upload_csv_to_sf_cli, org, dml, batch, record_type, wait_time
                    ): idx
                    for idx, batch in enumerate(batch_files)
                }
                for future in as_completed(future_to_idx):
                    idx = future_to_idx[future]
                    job_id = future.result()  # raises if a batch upload failed
                    indexed_jobs[idx] = job_id
                    log.info(f"[Batch {idx} uploaded -> job_id={job_id}]")

            job_ids = [indexed_jobs[i] for i in range(len(batch_files))]

            # 2. Retrieve results concurrently
            log.info(f"[Retrieve results for {len(job_ids)} jobs with up to {workers} threads.]")
            indexed_results = {}
            with ThreadPoolExecutor(max_workers=workers) as executor:
                future_to_idx = {
                    executor.submit(self.retrieve_job_results, org, job_id): idx
                    for idx, job_id in enumerate(job_ids)
                }
                for future in as_completed(future_to_idx):
                    idx = future_to_idx[future]
                    indexed_results[idx] = future.result()

            raw_results = [indexed_results[i] for i in range(len(job_ids))]

        success_files, fallout_files = _collect_result_files(raw_results)
        log.info(f"Success files: {success_files}")
        log.info(f"Fallout files: {fallout_files}")

        log.info("[Generate a dataframe for both success and fallout from upload.]")
        success_df = _concat_csvs(success_files)
        fallout_df = _concat_csvs(fallout_files)

        log.info("[Purge success and fallout files from disk.]")
        for file in success_files + fallout_files:
            Path(file).unlink(missing_ok=True)

        if cleanup_batches:
            for batch in batch_files:
                Path(batch).unlink(missing_ok=True)

        log.info("[Return success and fallout dataframes.]")
        return success_df, fallout_df

class DuckDB_Utility():
    def __init__(self) -> None:
        # default constructor
        # nothing here
        pass

    def establish_mssql_duck_db_connection(
        self,
        server: str,
        database: str,
        trusted_connection: str,
        alias: str,
    ) -> duckdb.DuckDBPyConnection:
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

    def query_records_from_db(self, connection: duckdb.DuckDBPyConnection, query: str) -> pd.DataFrame:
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

    def execute_dml_query(self, connection: duckdb.DuckDBPyConnection, query: str) -> None:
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

    def register_dataframe(
        self,
        connection: duckdb.DuckDBPyConnection,
        df: pd.DataFrame,
        df_name: str,
    ) -> None:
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

    def check_if_table_exists(
        self,
        connection: duckdb.DuckDBPyConnection,
        db: str,
        schema: str,
        table: str,
    ) -> bool:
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

    def truncate_table_in_db(
        self,
        connection: duckdb.DuckDBPyConnection,
        db: str,
        schema: str,
        table: str,
    ) -> None:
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

    def confirm_continue(self, prompt: str = "Do you want to continue? (y/n): ") -> bool:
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


    def qualified_table(self, alias: str, schema: str, table: str) -> str:
        return f"{alias}.{schema}.{table}"

    def build_join_predicate(self,
        key_columns: str | Sequence[str],
        source_alias: str = "src",
        target_alias: str = "tgt",
    ) -> str:
        """Build an AND-joined equality predicate for composite or single-key joins."""
        columns = [key_columns] if isinstance(key_columns, str) else list(key_columns)
        if not columns:
            raise ValueError("key_columns must contain at least one column name.")
        return " AND ".join(f"{target_alias}.{col} = {source_alias}.{col}" for col in columns)

    def sync_csv_to_mssql(
        self,
        connection: duckdb.DuckDBPyConnection,
        csv_path: str,
        alias: str,
        schema: str,
        table_name: str,
        key_columns: str | Sequence[str] = ("Account_Number_External_ID__c",),
        truncate_if_empty: bool = False,
        is_empty: bool = False,
    ) -> None:
        """Create a table from CSV if missing, or insert net-new rows by key(s)."""
        target = self.qualified_table(alias, schema, table_name)
        table_exists = self.check_if_table_exists(connection, alias, schema, table_name)

        if is_empty:
            if table_exists and truncate_if_empty:
                self.truncate_table_in_db(connection, alias, schema, table_name)
            else:
                log.info(f"[No accounts to load to: {table_name}]")
            return

        if table_exists:
            join_predicate = self.build_join_predicate(key_columns)
            query = f"""
                INSERT INTO {target}
                SELECT src.*
                FROM read_csv('{csv_path}', auto_detect=True) AS src
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM {target} AS tgt
                    WHERE {join_predicate}
                );
            """
        else:
            query = f"""
                CREATE TABLE {target} AS
                SELECT * FROM read_csv('{csv_path}', auto_detect=True);
            """

        self.execute_dml_query(connection, query)

    def replace_table_from_csv(
        self,
        connection: duckdb.DuckDBPyConnection,
        df: pd.DataFrame,
        csv_path: str,
        alias: str,
        schema: str,
        table_name: str,
    ) -> None:
        """Write DataFrame to CSV (no index) and replace/truncate the target table."""
        log.info(f"[Output query results to : {csv_path}]")
        df.to_csv(csv_path, index=False)

        if df.empty:
            self.truncate_table_in_db(connection, alias, schema, table_name)
            return

        target = self.qualified_table(alias, schema, table_name)
        query = f"""
            CREATE OR REPLACE TABLE {target} AS
            SELECT * FROM read_csv('{csv_path}', auto_detect=True);
        """
        self.execute_dml_query(connection, query)

    def write_and_sync_result(
        self,
        connection: duckdb.DuckDBPyConnection,
        df: pd.DataFrame,
        csv_path: str,
        alias: str,
        schema: str,
        table_name: str,
        key_columns: str | Sequence[str] = ("Account_Number_External_ID__c",),
    ) -> None:
        """Export non-empty result DataFrame to CSV and sync it into MSSQL."""
        if df.empty:
            return

        df.to_csv(csv_path, index=False)
        self.sync_csv_to_mssql(
            connection=connection,
            csv_path=csv_path,
            alias=alias,
            schema=schema,
            table_name=table_name,
            key_columns=key_columns,
            truncate_if_empty=False,
            is_empty=False,
        )
    def parse_sobject_with_record_id(
    self,
    df: pd.DataFrame,
    column: str,
    prefix: str,
    columns_rename: dict[str, str],
    drop_attributes: bool = True) -> pd.DataFrame:
        def _parse_sobject(val: Any) -> dict[str, Any]:
            if isinstance(val, dict):
                return val
            if pd.isna(val) or not str(val).strip():
                return {}
            loaded: Any = json.loads(val)
            return loaded if isinstance(loaded, dict) else {}

        parsed: pd.Series = df[column].apply(_parse_sobject)
        normalized: pd.DataFrame = pd.json_normalize(parsed)
        normalized.rename(columns=columns_rename, inplace=True)
        normalized = normalized.add_prefix(prefix)
        if drop_attributes:
            normalized = normalized.loc[
                :, ~normalized.columns.str.contains("attributes", case=False)
            ]
        df = pd.concat([df.drop(columns=[column]), normalized], axis=1)
        return df
