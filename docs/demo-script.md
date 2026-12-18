# Demo video script (about 2½ minutes)

A screen recording with voice-over. Record at 1080p with the browser zoomed to 110 to 125% so the text reads on a phone. Free tools: the Xbox Game Bar (Windows + G) on Windows, or Cmd + Shift + 5 on a Mac. Loom's free plan also works and gives you a share link.

Open these tabs before you start:

1. https://apgbulatao.github.io/portwatcher/
2. https://portwatcher.onrender.com/docs (open it a minute early so the free server is awake)
3. https://github.com/apgbulatao/portwatcher/actions
4. https://github.com/apgbulatao/portwatcher/blob/main/data/backtest/results.md

---

**0:00 to 0:20 · The problem** (page, top)

> "When a port slows down or closes, freight teams usually find out from a late vessel or an unhappy customer. I built a monitor that asks one question every week: is activity at this port unusual right now, and is there a likely reason? It uses only free public data."

**0:20 to 1:00 · The page** (scroll to Cebu, switch to "Since 2019", hover over December 2021)

> "Each port gets a plain-language status. The blue line is weekly port calls from IMF PortWatch, which estimates ship arrivals from satellite signals. The shaded band is the usual range for the past 12 weeks. A red triangle means an unusually low week. A circle means the data show a weather reason. Here's Typhoon Rai in December 2021: calls at Cebu dropped to 21 against a usual 50 to 62. The monitor found a PortWatch red alert, the storm track 39 kilometres away, and gusts of 189 km/h."

Open "Show the numbers" for a second.

> "Every flag shows the counts behind it and the data date. The page says 'unusual' and 'likely', never 'disrupted', because no source confirms a disruption."

**1:00 to 1:30 · How it runs** (Actions tab, then the API docs)

> "Every Wednesday morning a free GitHub Actions job downloads the new data, checks it, flags it, reruns the backtest and commits a dated snapshot. If anything fails, nothing is committed, so the page keeps the last good data. The same data are served by a FastAPI service in a Docker container on Render, and a daily check confirms the page and API are up and current."

On the API docs page, click `GET /health`, then "Try it out", then "Execute".

**1:30 to 2:10 · Does it work?** (backtest results)

> "I backtested it on 2019 to 2026. It caught 12 of 21 known typhoon, earthquake and lockdown events at these ports, mostly in the same week, while flagging about 8 weeks a year per port. A looser setting catches 17 but flags twice as often. And an honest result: a plain average rule caught 14, slightly better than mine. I kept the median rule because it's easier to explain, and I report the gap."

**2:10 to 2:30 · Limits and close** (back to the page footer)

> "The data are estimates and run about a week behind, so this is an early warning, not live tracking. About half the flags have no automatic explanation, and that's where freight experience comes in. The code, data and backtest are all on GitHub."
