import shutil
import subprocess
from typing import Literal
import logging as log
import coloredlogs
import re

# initialize the console logging to aid in time estimate of execution scripts
coloredlogs.install()


def export_salesforce_org(
    org: str,
    query: str,
    output_file: str,
    result_format: Literal["json", "csv"] = "csv",
    *,
    wait_minutes: int | None = None,
    return_result: bool = False,
) -> subprocess.CompletedProcess[str] | None:
    """
    Description: Bulk export records from Salesforce using Bulk API 2.0
                 (`sf data export bulk`) into a local file.

    Parameters:
                org             - string, sf org alias name or username
                query           - string, SOQL SELECT query (Bulk API 2.0 limits apply)
                output_file     - string, required file path where records are written
                result_format   - string, "csv" (default) or "json"
                wait_minutes    - int | None, optional timeout in minutes for --wait
                return_result   - bool, if True returns the CompletedProcess object
                                  (contains CLI status/job metadata, not the exported rows)

    Return:
                return_result = False: - None
                return_result = True:  - subprocess.CompletedProcess[str]
    """
    sf_executable = shutil.which("sf")
    if not sf_executable:
        raise FileNotFoundError("Could not find 'sf' CLI on PATH.")

    command = [
        sf_executable,
        "data",
        "export",
        "bulk",
        "--query",
        query,
        "--target-org",
        org,
        "--result-format",
        result_format,
        "--output-file",
        output_file,
    ]
    if wait_minutes is not None:
        command.extend(["--wait", str(wait_minutes)])

    print(command)

    log.info(f"[Exporting records from org: {org} to {output_file}]")
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        shell=False,
    )
    log.info(f"[Completed exporting records from org: {org}]")

    if result.returncode == 0:
        log.info("[Command succeeded]")
    else:
        log.error(f"[Command failed: {result.stderr or result.stdout}]")

    if return_result:
        log.info("[Returning result]")
        return result

    return None


org = "RCA-testing"
sf_query = f"""SELECT Id, Name, StageName, CloseDate, Opportunity_External_ID__c, Account.Account_Number_External_ID__c
              FROM Opportunity
              WHERE Opportunity_External_ID__c != NULL
              AND Account.Account_Number_External_ID__c != NULL"""
sf_query = re.sub(r'[\r\n]+', ' ', sf_query).strip()

#sf_query = """SELECT Id, Name, StageName, CloseDate, Opportunity_External_ID__c, Account.Account_Number_External_ID__c FROM Opportunity"""
loaded_opportunity_file = "CSV/OUTPUTS/opportunity_in_salesforce.csv"
export_salesforce_org(org, sf_query, output_file="opportunity_in_salesforce.csv", result_format="csv", wait_minutes = 10)
