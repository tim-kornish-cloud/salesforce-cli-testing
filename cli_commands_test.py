#run this command to connect an org to sf cli
"""
sf org login web --alias trailhead-org
"""

# run this command to query data
"""
sf data export bulk --query "SELECT Id, Name, Industry FROM Account" --output-file accounts.csv --wait 10 --target-org tlkornish@empathetic-badger-gt6npe.com
"""


# total time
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

# this is insanely slow compared to my upload and query process
