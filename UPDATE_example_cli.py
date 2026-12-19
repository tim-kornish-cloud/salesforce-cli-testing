"""
Author: Timothy Kornish
Created Date: December 18, 2026
Description: Query account records for update from salesforce on condition where Migrated_Record__c = True.
             output results to csv.
             connect duckdb to mssql.
             query account records from mssql with fields to update in salesforce.
             join mssql accounts with salesforce csv output accounts on Account_Number_External_ID__c.
             only retain salesforce Id and fields to be updated.
             convert SF Id and update fields to a csv.
             upload csv to salesforce on sf cli update command.
"""
