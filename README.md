# portwatcher

A port disruption monitor for five Philippine ports (Manila, Cebu, Batangas City, Davao and Subic Bay). It flags weeks when port call activity is unusual, using free public data from IMF PortWatch.

Work in progress, built one plan step at a time.

## Step 1: get data

```bash
pip install -r requirements.txt
python -m portwatch.fetch   # downloads daily port calls since 2019, 1,000 records per request
python -m portwatch.plot    # draws charts/<portid>_daily_calls.png
python -m pytest -q         # offline tests
```

If the live query service is over its shared per-minute limit (it often is), the script waits a minute twice, then downloads PortWatch's full CSV file once instead and keeps only the five ports.

Each download is saved twice: as a dated snapshot in `data/snapshots/<YYYY-MM-DD>/<portid>.csv` (kept, so later revisions to PortWatch's preliminary numbers can be measured) and as `data/latest/<portid>.csv`. A download that is empty, has missing fields, the wrong port or duplicate dates is rejected and not saved.

The **Refresh PortWatch data** GitHub Actions workflow runs the same steps, then commits the snapshot and charts back to the branch. It runs when the code changes, or by hand from the Actions tab. The weekly schedule comes in step 8.

## Data and credit

Source: International Monetary Fund, [PortWatch](https://portwatch.imf.org). Port calls are estimates derived from satellite ship signals (AIS), and the data here have been transformed (filtered to five ports and re-formatted). Used for non-commercial purposes under the [IMF terms](https://www.imf.org/en/about/copyright-and-terms).
