**What request retries buy: kill of b2, 100 connections**

| System | Retries | Runs | Client errors | Error % of requests | Detection s | Requests |
|---|---|---|---|---|---|---|
| Python LC | retries on | 3 | 0 ± 0 | 0.000 | 2.29 ± 0.21 | 219379 ± 2397 |
| Python LC | retries off | 3 | 10871 ± 698 | 4.794 | 2.29 ± 0.19 | 226777 ± 1819 |
| HAProxy leastconn | retries on | 3 | 0 ± 0 | 0.000 | 2.82 ± 0.06 | 232626 ± 400 |
| HAProxy leastconn | retries off | 3 | 83762 ± 6677 | 27.235 | 2.85 ± 0.00 | 307549 ± 7014 |
