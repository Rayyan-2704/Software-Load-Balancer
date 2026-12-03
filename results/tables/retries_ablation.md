**What request retries buy: kill of b2, 100 connections**

| System | Retries | Runs | Client errors | Error % of requests | Detection s | Requests |
|---|---|---|---|---|---|---|
| Python LC | retries on | 3 | 0 ± 0 | 0.000 | 2.27 ± 0.21 | 243952 ± 729 |
| Python LC | retries off | 3 | 19685 ± 1740 | 7.579 | 2.27 ± 0.21 | 259738 ± 1291 |
| HAProxy leastconn | retries on | 3 | 0 ± 0 | 0.000 | 2.85 ± 0.00 | 237410 ± 571 |
| HAProxy leastconn | retries off | 3 | 135678 ± 285 | 37.032 | 2.85 ± 0.00 | 366381 ± 56 |
