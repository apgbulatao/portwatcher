# Backtest results

Rule: weekly median ± 3 × MAD over 12 weeks, plus likely-closure days. An event counts as caught if a flag lands during it or within 14 days after.

**Recall: 12 of 21 event-port pairs caught by either rule (12 by the weekly rule, 6 by closure days).**

## Events

| event                     | port          | start      | weekly   | closure   | either   |   weeks_late |
|:--------------------------|:--------------|:-----------|:---------|:----------|:---------|-------------:|
| KAMMURI-19                | Subic Bay     | 2019-11-26 | yes      | no        | yes      |            1 |
| KAMMURI-19                | Batangas City | 2019-11-26 | no       | no        | no       |              |
| KAMMURI-19                | Manila        | 2019-11-26 | no       | no        | no       |              |
| COVID-19 Luzon lockdown   | Subic Bay     | 2020-03-17 | yes      | no        | yes      |            3 |
| COVID-19 Luzon lockdown   | Batangas City | 2020-03-17 | yes      | no        | yes      |            8 |
| COVID-19 Luzon lockdown   | Manila        | 2020-03-17 | yes      | no        | yes      |            2 |
| MOLAVE-20                 | Batangas City | 2020-10-24 | yes      | yes       | yes      |            0 |
| MOLAVE-20                 | Manila        | 2020-10-24 | yes      | yes       | yes      |            1 |
| GONI-20                   | Subic Bay     | 2020-10-28 | no       | no        | no       |              |
| GONI-20                   | Batangas City | 2020-10-28 | yes      | yes       | yes      |            0 |
| GONI-20                   | Manila        | 2020-10-28 | yes      | yes       | yes      |            0 |
| VAMCO-20                  | Subic Bay     | 2020-11-09 | no       | no        | no       |              |
| VAMCO-20                  | Batangas City | 2020-11-09 | yes      | no        | yes      |            1 |
| VAMCO-20                  | Manila        | 2020-11-09 | yes      | no        | yes      |            0 |
| RAI-21                    | Cebu          | 2021-12-13 | yes      | yes       | yes      |            0 |
| NORU-22                   | Subic Bay     | 2022-09-22 | no       | no        | no       |              |
| NORU-22                   | Manila        | 2022-09-22 | no       | no        | no       |              |
| Earthquake in Philippines | Cebu          | 2025-09-30 | no       | no        | no       |              |
| KALMAEGI-25               | Cebu          | 2025-11-01 | yes      | yes       | yes      |            0 |
| FUNG-WONG-25              | Subic Bay     | 2025-11-04 | no       | no        | no       |              |
| FUNG-WONG-25              | Manila        | 2025-11-04 | no       | no        | no       |              |

## Threshold sensitivity (weekly rule; flags per port per year)

| threshold   | weekly_recall   |   Manila |   Cebu |   Batangas City |   Davao |   Subic Bay |
|:------------|:----------------|---------:|-------:|----------------:|--------:|------------:|
| 1.5 x MAD   | 19/21           |     21.7 |   21.3 |            19.9 |    20.2 |        21.4 |
| 2 x MAD     | 17/21           |     16   |   15.4 |            15.7 |    14.1 |        14.3 |
| 3 x MAD     | 12/21           |      8.3 |    7.9 |             8.7 |     7   |         6.6 |
| 4 x MAD     | 6/21            |      3.9 |    4.4 |             5.1 |     3.9 |         3.4 |

## Comparison with simpler rules (same number of flagged weeks per port)

| rule                | weekly_recall   |   flags_all_ports |
|:--------------------|:----------------|------------------:|
| median_mad          | 12/21           |               297 |
| plain_average       | 14/21           |               297 |
| same_week_last_year | 12/21           |               297 |

## Stability across snapshots

| port          | from       | to         |   weeks_compared |   flags_changed |
|:--------------|:-----------|:-----------|-----------------:|----------------:|
| Manila        | 2026-12-16 | 2026-12-18 |              414 |               0 |
| Cebu          | 2026-12-16 | 2026-12-18 |              414 |               0 |
| Batangas City | 2026-12-16 | 2026-12-18 |              414 |               0 |
| Davao         | 2026-12-16 | 2026-12-18 |              414 |               0 |
| Subic Bay     | 2026-12-16 | 2026-12-18 |              414 |               0 |

## Why were weeks flagged? (automatic first pass)

Weather-linked: a PortWatch event, a storm within 300 km or gusts of 65 km/h or more. Holiday: a Philippine public holiday in the week (and no weather evidence). The full list, with an empty column for hand review, is in `data/backtest/hand_review.csv`.

| port          | weather-linked   | holiday   | unexplained   |   total |
|:--------------|:-----------------|:----------|:--------------|--------:|
| Batangas City | 15 (22%)         | 19 (28%)  | 33 (49%)      |      67 |
| Cebu          | 13 (21%)         | 19 (31%)  | 29 (48%)      |      61 |
| Davao         | 2 (4%)           | 19 (35%)  | 33 (61%)      |      54 |
| Manila        | 11 (17%)         | 20 (31%)  | 33 (52%)      |      64 |
| Subic Bay     | 12 (24%)         | 14 (27%)  | 25 (49%)      |      51 |
| All ports     | 53 (18%)         | 91 (31%)  | 153 (52%)     |     297 |

For comparison, 29% of all weeks since 2019 contain a public holiday, so a holiday in a flagged week is a lead to check by hand, not proof.
