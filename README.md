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

## Step 2: flag unusual weeks and likely-closure days

```bash
python -m portwatch.flags   # writes data/flags/ and charts/<portid>_flags.png
```

| Label | Rule |
|---|---|
| Unusually low / high week | The week's total calls fall outside the median ± 3 × MAD (median absolute deviation) of the previous 12 weeks. If the MAD is zero, the week shows "not enough variation". |
| Likely closure | A day's calls are at or below 20% of the median daily calls over the previous 12 weeks. Only judged when that median is at least 5 calls a day; quieter days show "too quiet to judge". |

Weeks are 7-day blocks ending on the weekday of the latest data date, so the newest week is always complete.

The plan started at 2 × MAD. On 2019 to 2026 data that flagged about 15 weeks a year per port, three times the evaluation plan's ceiling of about 5, so the default is 3 × MAD (about 7 to 9 a year). Step 4's backtest tunes this further. Results on the 15 Dec 2026 snapshot:

| Port | Unusual weeks per year | Likely-closure days, 2019 to 2026 | Known events caught (weekly flag within 3 weeks) |
|---|---|---|---|
| Manila | 8.5 | 3 (1 Nov 2020 Goni, 29 Oct 2022 Nalgae, 24 Oct 2024 Trami) | 2020 lockdown, Goni 2020, Rai 2021 |
| Cebu | 7.9 | 33 | Rai 2021, Fung-wong 2025 |
| Batangas City | 8.7 | 36 | Goni 2020 (high), Fung-wong 2025 |
| Davao | 7.0 | 49 | 2020 lockdown, Goni 2020, Fung-wong 2025 |
| Subic Bay | 6.6 | 0 (too quiet to judge) | Kammuri 2019 |

Early-January holiday dips still show as unusually low weeks; marking holidays comes with the weather reasons and backtest.

## Step 3: weather reasons

```bash
python -m portwatch.context   # downloads events, storm tracks and gusts to data/context/
python -m portwatch.flags     # flags now carry a reason where the evidence supports one
```

A flagged week or likely-closure day is **weather-linked** when, during that period or the day before, at least one of these holds:

| Evidence | Source | Starting threshold |
|---|---|---|
| A disruption event lists the port as affected | PortWatch disruptions database (orange and red alerts) | Any overlap |
| A tropical cyclone track passes nearby | IBTrACS v04r01, Western Pacific | Within 300 km of the port |
| Strong wind at the port | Open-Meteo daily maximum wind gust | 65 km/h or more (about the 97th to 99th percentile at these ports) |

The reason is written out in plain words, for example "PortWatch alert: RAI-21 (red alert); storm within 300 km: Rai (39 km); wind gusts up to 189 km/h". Flags without such evidence get no reason: the page will still say "unusual", never "disrupted".

Check against the plan's named storms (15 Dec 2026 snapshot):

| Storm | Port | Flag | Reason found |
|---|---|---|---|
| Kammuri, Dec 2019 | Subic Bay | Unusually low week ending 6 Dec 2019 (0 calls) | PortWatch red alert, track 162 km away, gusts 92 km/h |
| Goni, Nov 2020 | Manila | Likely closure, 1 Nov 2020 (5 calls) | PortWatch red alert, track 59 km away, gusts 88 km/h |
| Goni, Nov 2020 | Batangas City | Likely closure, 1 Nov 2020; unusually high week after (ships sheltering) | PortWatch red alert, track 42 km away, gusts 105 km/h |
| Rai, Dec 2021 | Cebu | Unusually low weeks ending 17 and 24 Dec 2021; closure days 16, 17 and 22 Dec | PortWatch red alert, track 39 km away, gusts 189 km/h |

Manila's other two closure days are also weather-linked: Nalgae (29 Oct 2022, 15 km) and Trami (24 Oct 2024, gusts 83 km/h). At the smaller ports most closure days still have no weather reason, which step 4's backtest will look at.

## Data and credit

Source: International Monetary Fund, [PortWatch](https://portwatch.imf.org). Port calls are estimates derived from satellite ship signals (AIS), and the data here have been transformed (filtered to five ports and re-formatted). Used for non-commercial purposes under the [IMF terms](https://www.imf.org/en/about/copyright-and-terms).

Storm tracks: Knapp et al., International Best Track Archive for Climate Stewardship (IBTrACS) v04r01, NOAA National Centers for Environmental Information (public domain). Weather: [Open-Meteo.com](https://open-meteo.com/) historical weather API, CC BY 4.0.
