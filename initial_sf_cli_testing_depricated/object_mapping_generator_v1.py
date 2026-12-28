"""
Author: Timothy Kornish
CreatedDate: September - 15 - 2026
Description:
             # log into salesforce via Salesforce CLI (JWT)
             # call sobject describe via Salesforce CLI for each object
             # convert return values into pandas dataframe
             # add empty columns for source system to map to target SF fields
             # write dfs to an excel file with one tab per object
"""

import os
import json
import subprocess
import numpy as np
import pandas as pd
from custom_db_utilities import Custom_Utilities
from credentials import Credentials


def login_with_sf_cli(username, consumer_key, privatekey_file, alias="dev_org", instance_url="https://test.salesforce.com"):
    """
    Authenticate to Salesforce using the Salesforce CLI (JWT flow).
    Remove `instance_url` or change to "https://login.salesforce.com" for Production.
    """
    cmd = [
        "sf", "org", "login", "jwt",
        "--username", username,
        "--client-id", consumer_key,
        "--jwt-key-file", privatekey_file,
        "--instance-url", instance_url,
        "--alias", alias,
        "--json"
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)

    if result.returncode != 0:
        raise RuntimeError(f"Salesforce CLI login failed:\n{result.stderr or result.stdout}")

    return alias


def retrieve_object_metadata_cli(target_org, sobject_name, fields_metadata_to_keep):
    """
    Retrieve Salesforce object metadata using `sf sobject describe` and return as a DataFrame.
    """
    cmd = [
        "sf", "sobject", "describe",
        "--sobject", sobject_name,
        "--target-org", target_org,
        "--json"
    ]
    # Note: shell=True is occasionally needed on Windows if `sf` is a .cmd wrapper
    result = subprocess.run(cmd, capture_output=True, text=True, check=False, shell=(os.name == "nt"))

    if result.returncode != 0:
        raise RuntimeError(f"Failed to describe '{sobject_name}':\n{result.stderr or result.stdout}")

    payload = json.loads(result.stdout)
    fields = payload.get("result", {}).get("fields", [])

    # Build DataFrame keeping only requested metadata properties
    metadata_df = pd.DataFrame(fields)
    available_cols = [col for col in fields_metadata_to_keep if col in metadata_df.columns]
    metadata_df = metadata_df[available_cols].copy()

    # Optional: format picklistValues into a readable comma-separated string
    if "picklistValues" in metadata_df.columns:
        metadata_df["picklistValues"] = metadata_df["picklistValues"].apply(
            lambda vals: ", ".join([v.get("value", "") for v in vals if v.get("active", True)])
            if isinstance(vals, list) else ""
        )

    return metadata_df


def generate_object_mapping(target_org, sobject_name, fields_metadata_to_keep, target_column_rename_dict, source_columns_to_add, add_source_on_left=True):
    """
    Description: retrieve salesforce object metadata and reformat for a mapping document sheet
    Parameters:

    target_org                  - String, SF CLI org alias or username
    sobject_name                - String, api name of sf object
    fields_metadata_to_keep     - list, which metadata properties of each field to keep
    target_column_rename_dict   - dict, rename metadata properties for mapping document columns
    source_columns_to_add       - list, add source system mapping columns to mapping document sheet
    add_source_on_left = True   - boolean, add source system columns on left of target system columns

    Return:                     - pandas df, return mapping sheet as a df to be written to excel file at end of script
    """
    # retrieve metadata via Salesforce CLI and load into pandas dataframe
    metadata_df = retrieve_object_metadata_cli(target_org, sobject_name, fields_metadata_to_keep)
    # rename columns to use target as prefix
    metadata_df.rename(columns=target_column_rename_dict, inplace=True)
    # add mapping fields to metadata fields and return new df
    mapping_df = Utils.add_mapping_fields(metadata_df, source_columns_to_add, add_source_on_left)
    # add target object column with object name
    mapping_df['Target Object'] = sobject_name
    # return mapping df with source to target mapping columns set up
    return mapping_df


# show all columns in print output
pd.set_option('display.max_columns', None)

# create an instance of the custom utilities class used to format and modify dataframe data
Utils = Custom_Utilities()
# create instance of credentials class where creds are stored to load into the script
Cred = Credentials()

# declare which environment this script will perform operations against
sf_environment = 'Dev'
sf_database = "Salesforce"

# set up directory pathway to load csv data and output fallout and success results to
dir_path = os.path.dirname(os.path.realpath(__file__))

# get credentials
sf_username = Cred.get_username(sf_database, sf_environment)
sf_consumer_key = Cred.get_consumer_key(sf_database, sf_environment)
sf_privatekey_file = Cred.get_privatekey_file(sf_database, sf_environment)

# Log into Salesforce via CLI (or comment this line out if you are already authenticated locally)
target_org = login_with_sf_cli(
    username=sf_username,
    consumer_key=sf_consumer_key,
    privatekey_file=sf_privatekey_file,
    alias=sf_environment,
    instance_url="https://test.salesforce.com"  # change to https://login.salesforce.com for Prod
)

# set list of field metadata to keep
fields_metadata_to_keep = [
    'name', 'label', 'type', 'length', 'precision',
    'unique', 'nillable', 'picklistValues', 'custom', 'calculated'
]

# create list of source system columns to add to beginning of mapping document
source_columns_to_add = [
    'Source DB', 'Source Object', 'Source Field', 'Source Field Data Type',
    'Source Field Description', 'Transformation Logic', 'Map Field', 'Target Object'
]

# target field renaming dictionary
target_column_rename_dict = {
    'name': 'Target Field API name',
    'label': 'Target Field Lable',
    'type': 'Target Field Type',
    'length': 'Target Field Length',
    'precision': 'Target Field Precision',
    'unique': 'Target Field is Unique',
    'nillable': 'Target Field is nillable',
    'picklistValues': 'Target Field Picklist Values',
    'custom': 'Target Field is custom',
    'calculated': 'Target Field is Calculated'
}

# set objects to grab metadata for (also used as sheet names)
objects = [
    "Account", "Contact", "Opportunity", "SBQQ__Quote__c",
    "SBQQ__QuoteLine__c", "Order", "OrderItem", "Contract", "SBQQ__Subscription__c"
]

# loop through all objects and create a mapping dataframe for each
dfs = []
for sobject in objects:
    mapping_df = generate_object_mapping(
        target_org, sobject, fields_metadata_to_keep,
        target_column_rename_dict, source_columns_to_add,
        add_source_on_left=True
    )
    dfs.append(mapping_df)

# mapping document file name
file_name = "Mapping_Document_2.xlsx"
# name of each sheet in mapping document that coordinates to each dataframe in dfs
sheet_names = objects
# output dataframes in excel file
Utils.write_df_to_excel(dfs, file_name, sheet_names)
