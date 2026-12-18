"""
Author: Timothy Kornish
Created Date: December 17, 2026
Description: Link a sf trailhead org to salesforce cli.
             Query records from the org.
             Output query results into a csv in the same folder as this script.
"""

#run this command to connect CPQ trailhead org to sf cli
"""
sf org login web --alias trailhead-org
"""

# run this command to query data
"""
example 1: username
sf data export bulk --query "SELECT Id, Name, Industry FROM Account" --output-file accounts.csv --wait 10 --target-org tlkornish@empathetic-badger-gt6npe.com

example 2: org alias
sf data export bulk --query "SELECT Id, Name, Industry FROM Account" --output-file accounts_using_alias.csv --target-org trailhead-org
# data will not be exported without running the line below
sf data export resume --job-id <job_id number shown in console>
"""

# total time
# this is using --wait, which may be the cause for being so slow
# without --wait, the export seems to fail silently
"""
 ✔creating query job 10.59s
 ✔processing the job 45.76s
 ✔exporting records 919ms

  Status: JobComplete
 Job Id:
 750g800000YcowOAAR (​https://empathetic-badger-gt6npe-dev-ed.trailblaze.my.salesforce.com/lightning/setup/AsyncApiJobSt
 tus/page?address=%2F750g800000YcowOAAR​)
 Elapsed Time: 57.28s

63 records written to accounts.csv
"""

#run this command to connect RCA org to sf cli
"""
sf org login web --alias RCA-testing

# to confirm org was added successfully and is connected

sf org list --all
"""

### Example query


"""
"""
import subprocess
import logging as log
import coloredlogs

# initialize the console logging to aid in time estimate of execution scripts
coloredlogs.install()

# Define the command as a list of arguments
# Note: On Windows, use 'sf.cmd' or set shell=True if 'sf' isn't recognized directly
query = "SELECT Id, Name, Industry FROM Account"
org = "trailhead-org"
output_file = "./CSV/OUTPUTS/accounts_using_python_script.csv"

command = [
    "sf",
    "data",
    "query",
    "bulk",
    "--query",
    f"{query}",
    "--target-org",
    f"{org}",
    "--result-format",
    "csv",
    "--output-file",
    f"{output_file}"
]

# Execute the command
log.info(f"[executing sf cli command on org: {org}]")
result = subprocess.run(
    command,
    capture_output=True,
    text=True,
    shell=True,  # Often required on Windows to resolve the 'sf' PATH shim
)
log.info(f"[completed sf cli command on org: {org}]")

# Check if the command succeeded
if result.returncode == 0:
  log.info("Command succeeded")
else:
  log.exception(f"Command failed: {result.stderr or result.stdout}")


### example inserted

"""
sf data import bulk --file path/to/data.csv --sobject Account --target-org my-org --wait 10
sf data upsert bulk --file path/to/data.csv --sobject Account --external-id External_Id__c --target-org my-org --wait 10
"""
