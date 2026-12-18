# Port Disruption Monitor

**Is activity at this port unusual right now, and is there a likely reason?**

A weekly monitor for five Philippine ports (Manila, Cebu, Batangas City, Davao and Subic Bay). It flags unusual port call activity, labels likely closures, and attaches a weather reason when the evidence supports one, using only free public data.

- **Live page:** https://apgbulatao.github.io/portwatcher/
- **API:** https://portwatcher.onrender.com/docs (free server; the first call after a quiet spell takes about a minute)
- **Demo video:** _coming soon_

## The problem

When a port slows down or closes, a freight team usually finds out from a late vessel or an unhappy customer. An early "this port looks unusual this week" prompts a check on bookings, ETAs and customer updates before problems surface. Commercial port-congestion feeds cost money. This project asks how far free public data can get.

## What it does

Every Wednesday morning (Manila time), after IMF PortWatch's weekly update, the monitor:

1. Downloads daily port calls (ships arriving) since 2019 for the five ports, and keeps a dated snapshot of every pull.
2. Sums them by week and flags a week as **unusual** when its total falls outside the usual range of the previous 12 weeks (median ± 3 × median absolute deviation).
3. Flags a **likely closure** on any day when calls drop to 20% or less of the usual daily level (busy ports only).
4. Labels a flag **weather-linked** when a PortWatch hazard alert lists the port, a tropical cyclone passes within 300 km, or wind gusts at the port reach 65 km/h.
5. Publishes a page with a chart and a plain-language sentence for each port, and serves the same data through an API.

Example output: *"Cebu had unusually low port activity in the week to 17 Dec 2021: 21 port calls, against a usual range of 50 to 62. Calls nearly stopped on 16 Dec 2021, 17 Dec 2021, so the port was likely closed. Likely reason: PortWatch alert: RAI-21 (red alert); storm within 300 km: Rai (39 km); wind gusts up to 189 km/h."*

## Design

```mermaid
flowchart LR
  subgraph Sources["Free public data"]
    PW["IMF PortWatch<br/>daily port calls,<br/>disruption events"]
    IB["NOAA IBTrACS<br/>storm tracks"]
    OM["Open-Meteo<br/>wind gusts"]
  end
  subgraph Actions["GitHub Actions, Wednesdays 07:00 Manila"]
    F["fetch + validate"] --> FL["flag weeks<br/>and closure days"] --> R["attach weather<br/>reasons"] --> BT["backtest"] --> EX["export JSON"]
  end
  PW --> F
  PW & IB & OM --> R
  EX -->|commit snapshot| Repo[("Git repo<br/>CSV snapshots")]
  Repo --> Pages["GitHub Pages<br/>web page"]
  Repo --> Render["Render: Docker<br/>FastAPI + SQLite"]
  Mon["Daily monitor"] -.checks.-> Pages & Render
```

| Part | Choice | Why |
|---|---|---|
| Data | IMF PortWatch (satellite ship signals), with NOAA IBTrACS and Open-Meteo for context | Free and global, updated weekly, allowed for non-commercial reuse with credit |
| Rules | Median ± 3 × MAD over 12 weeks; closure at ≤ 20% of the daily median | Simple and explainable, and hard to throw off with one extreme week |
| Pipeline | Python and pandas on a scheduled GitHub Actions workflow | Free; every run is logged; snapshots are versioned in git |
| Storage and API | SQLite rebuilt from the CSVs, served by FastAPI in a Docker container on Render | No database server to run or pay for; the container runs anywhere |
| Page | Static HTML, CSS and JavaScript on GitHub Pages | Always on, free, no build step; works even when the API is asleep |
| Reliability | Validation before commit, last good data kept on failure, `/health` with a staleness flag, daily monitor | A failed refresh never shows broken data, and a missed update is noticed |

PortWatch's live query service has a shared per-minute quota that is often used up. When it refuses, the pipeline falls back to PortWatch's bulk CSV file (about 6 million rows, streamed and filtered in about 20 seconds).

## Results

Backtest over January 2019 to December 2026 ([full results](data/backtest/results.md), rerun after every refresh):

| Measure | Result |
|---|---|
| Known events caught | **12 of 21** event-port pairs (PortWatch typhoon and earthquake alerts at these ports, plus the 2020 Luzon lockdown), most in the same week |
| False-alarm rate | 7 to 9 unusual weeks per port per year |
| Closure days at Manila | 3 since 2019, all on typhoon days: Goni (1 Nov 2020), Nalgae (29 Oct 2022), Trami (24 Oct 2024) |
| Looser threshold (2 × MAD) | Catches 17 of 21, but flags 14 to 16 weeks a year per port |
| Plain 12-week average, same number of flags | Caught 14 of 21, **beating this rule's 12** |
| "Same week last year", same number of flags | Caught 12 of 21 |
| Why weeks were flagged | 18% weather-linked, 31% contain a public holiday (base rate 29%), 52% unexplained |

## Limits

- **Flags show unusual activity, not confirmed disruption.** No source confirms when a port was disrupted, so the page says "unusual" and "likely", never "disrupted".
- Port calls are **estimates** from satellite ship signals (AIS) and are revised. Data run 4 to 11 days behind, so this is a weekly early warning, not live tracking.
- The rule misses some events (Fung-wong 2025 and Noru 2022 at Manila and Subic Bay), and about half of flagged weeks have no automatic explanation.
- A plain average did slightly better in the backtest. The median/MAD rule is kept because it is easier to explain and less sensitive to single extreme weeks, but the gap is reported.
- At quieter ports (Subic Bay averages about 2.5 calls a day) a zero day is normal, so likely-closure days are not judged there.
- Congestion and waiting times are out of scope: no free data source covers them.

## Run it yourself

```bash
pip install -r requirements.txt
python -m portwatch.fetch      # download port calls (all five ports)
python -m portwatch.context    # download events, storm tracks and weather
python -m portwatch.flags      # flag weeks and closure days, with reasons
python -m portwatch.backtest   # print the backtest tables
python -m portwatch.export     # build SQLite and the page data
uvicorn portwatch.api:app      # page at http://127.0.0.1:8000, API docs at /docs
python -m pytest -q            # tests
```

Or with Docker: `docker build -t portwatcher . && docker run -p 8000:8000 portwatcher`.

| Endpoint | Returns |
|---|---|
| `GET /health` | Status (`ok` or `stale`), data date, days old, last successful refresh |
| `GET /api/ports` | The five ports, each with its latest week in plain language |
| `GET /api/ports/{portid}` | One port: label, reason, counts, usual range, closure days |
| `GET /api/ports/{portid}/weekly?since=YYYY-MM-DD` | Weekly calls, usual range, status and reason |
| `GET /api/ports/{portid}/daily?since=YYYY-MM-DD` | Daily calls |
| `GET /api/ports/{portid}/closures` | Likely-closure days with reasons |

How each step was built and checked: [docs/build-log.md](docs/build-log.md).

## Data and credit

Source: International Monetary Fund, [PortWatch](https://portwatch.imf.org). Port calls are estimates derived from satellite ship signals (AIS), and the data here have been transformed (filtered to five ports, summed by week and compared with recent weeks). Used for non-commercial purposes under the [IMF terms](https://www.imf.org/en/about/copyright-and-terms).

Storm tracks: Knapp et al., International Best Track Archive for Climate Stewardship (IBTrACS) v04r01, NOAA National Centers for Environmental Information (public domain). Weather: [Open-Meteo.com](https://open-meteo.com/) historical weather API, CC BY 4.0. Holidays: the `holidays` Python package (MIT).
