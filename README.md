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

## Step 4: backtest

```bash
python -m portwatch.backtest   # prints the tables and writes data/backtest/results.md and hand_review.csv
```

The full, current results are in [`data/backtest/results.md`](data/backtest/results.md); the workflow reruns them after every refresh. Summary from the 15 Dec 2026 snapshot:

- **Known events:** 21 event-port pairs (12 PortWatch disruption events that list one of our ports, plus the March 2020 Luzon lockdown at Manila, Batangas City and Subic Bay). At 3 × MAD, 12 of 21 were flagged, most in the same week (0 weeks late). Goni, Molave, Vamco and Rai were caught at the ports they hit hardest. Fung-wong 2025 and Noru 2022 at Manila and Subic Bay, the September 2025 Cebu earthquake and Kammuri at Manila and Batangas City were missed.
- **Flags per year and sensitivity:**

  | Threshold | Events caught | Unusual weeks per port per year |
  |---|---|---|
  | 1.5 × MAD | 19 of 21 | 20 to 22 |
  | 2 × MAD | 17 of 21 | 14 to 16 |
  | 3 × MAD (default) | 12 of 21 | 7 to 9 |
  | 4 × MAD | 6 of 21 | 3 to 5 |

  No setting meets both goals: catching most events needs 2 × MAD, but that flags 3 times more weeks than the evaluation plan's ceiling of about 5 a year. 3 × MAD stays the default as the middle ground.
- **Simpler rules:** given the same number of flagged weeks, a plain 12-week average (mean ± SD) caught 14 of 21 events, our median/MAD rule 12, and "same week last year" 12. **The median/MAD rule does not beat the plain average on this data.** It is kept because it is harder to throw off with one extreme week, but this is a known limit.
- **Why weeks were flagged:** 18% of flagged weeks are weather-linked, 31% contain a public holiday and 52% have no automatic explanation. 29% of all weeks contain a holiday, so holidays explain little on their own. `hand_review.csv` lists every flagged week with an empty column for marking by hand.
- **Stability:** between the 15 and 16 Dec 2026 snapshots (PortWatch published its weekly update in between), 1 of 413 weekly flags changed, at Manila. This fills in as weekly snapshots build up.

## Step 5: store and serve

```bash
python -m portwatch.db              # builds data/portwatch.sqlite from the CSV files (not stored in git)
uvicorn portwatch.api:app --reload  # then open http://127.0.0.1:8000/docs
```

| Endpoint | Returns |
|---|---|
| `GET /health` | Data date, days since then, last successful refresh |
| `GET /api/ports` | The five ports, each with its latest week in plain language |
| `GET /api/ports/{portid}` | One port's latest status: label, reason, counts, usual range, closure days |
| `GET /api/ports/{portid}/weekly?since=YYYY-MM-DD` | Weekly calls, normal range, status and reason |
| `GET /api/ports/{portid}/daily?since=YYYY-MM-DD` | Daily calls |
| `GET /api/ports/{portid}/closures` | Likely-closure days with reasons |

Example summary: "Cebu had unusually low port activity in the week to 17 Dec 2021: 21 port calls, against a usual range of 50 to 62. Calls nearly stopped on 16 Dec 2021, 17 Dec 2021, so the port was likely closed. Likely reason: PortWatch alert: RAI-21 (red alert); storm within 300 km: Rai (39 km); wind gusts up to 189 km/h."

Every response that describes a port carries the IMF credit line and a note that the numbers are estimates.

## Step 6: the web page

The page lives in `site/` (plain HTML, CSS and JavaScript, no build step). It reads `site/data/*.json`, which `python -m portwatch.export` writes from the same functions the API uses, so it works two ways:

- **Behind the API:** `uvicorn portwatch.api:app` serves the page at `/` next to `/api` and `/health`.
- **As static files:** any static host (for example GitHub Pages) can serve `site/` as it is.

To look at it locally: `python -m portwatch.export && python -m http.server -d site 8000`, then open http://127.0.0.1:8000.

Each port shows a plain-language label (Normal, Unusual activity, Likely closure) with an icon, the summary sentence and reason, the counts behind it, a weekly chart (2 years or since 2019) with the usual range, flagged weeks, weather-linked rings and closure days, a hover readout, and a "Show the numbers" table. The page header shows the newest data date and an "estimates" note; the footer carries the IMF, NOAA and Open-Meteo credits. Light and dark modes follow the device setting.

## Step 7: deploy

Everything runs on free tiers:

| Part | Where | How it updates |
|---|---|---|
| Weekly refresh | GitHub Actions (`refresh-data.yml`) | Downloads, flags, backtests, exports, and commits the snapshot |
| Web page | GitHub Pages (`pages.yml`), at https://apgbulatao.github.io/portwatcher/ | Republished after every refresh on `main` and whenever `site/` changes |
| API | Render free web service from the `Dockerfile` (`render.yaml`), at https://portwatcher.onrender.com (docs at `/docs`) | Render rebuilds the container on every commit to `main` |

The container (`Dockerfile`) installs the code, builds the SQLite database and page data from the committed CSVs, and runs `uvicorn` on `$PORT` (default 8000) with a `/health` check. CI (`docker.yml`) builds it and checks `/health`, `/api/ports` and the page on every pull request.

Run it yourself:

```bash
docker build -t portwatcher .
docker run -p 8000:8000 portwatcher   # http://127.0.0.1:8000 and /docs
```

Render's free plan sleeps after 15 idle minutes, so the first API call after a quiet spell takes about a minute. The page does not depend on the API: it reads the same data as static files.

## Step 8: automate and monitor

- **Weekly refresh:** `refresh-data.yml` runs every Wednesday at 07:00 Manila time (Tuesday 23:00 UTC), about 9 hours after PortWatch's Tuesday update. It downloads, validates, flags, backtests and exports, then commits the dated snapshot to `main`. Pages republishes and Render redeploys from that commit.
- **Validation and last good data:** a download that is empty, has missing fields, the wrong port, duplicate dates or negative counts is rejected. If any port fails, the run stops before committing, so the page and API keep the last good data and show its date. Context sources (events, storms, weather) keep their last good file if they fail.
- **Health check:** `GET /health` reports the data date, how many days old it is, the last successful refresh and `"status": "stale"` once the data are more than 14 days old (a missed weekly update).
- **Monitor:** `monitor.yml` runs daily at 09:00 Manila and after each publish. It checks that the page loads with five ports and recent data, and that the API's `/health` says `ok`. A failed run shows in the Actions tab, and GitHub emails the repo owner about failed scheduled runs.

## Data and credit

Source: International Monetary Fund, [PortWatch](https://portwatch.imf.org). Port calls are estimates derived from satellite ship signals (AIS), and the data here have been transformed (filtered to five ports and re-formatted). Used for non-commercial purposes under the [IMF terms](https://www.imf.org/en/about/copyright-and-terms).

Storm tracks: Knapp et al., International Best Track Archive for Climate Stewardship (IBTrACS) v04r01, NOAA National Centers for Environmental Information (public domain). Weather: [Open-Meteo.com](https://open-meteo.com/) historical weather API, CC BY 4.0.
