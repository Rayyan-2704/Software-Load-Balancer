**Effect of added RTT on the backend link (200 connections, b2 killed mid-run)**

| System | Added RTT ms | Runs | Req/s | p50 ms | p99 ms | Detection s | Re-admission s | Errors | LB CPU % |
|---|---|---|---|---|---|---|---|---|---|
| HAProxy leastconn | 0 | 3 | 10245 ± 27 | 9.7 ± 0.1 | 312.5 ± 0.2 | 2.85 ± 0.00 | 1.85 ± 0.00 | 0 | 34 ± 0 |
| HAProxy leastconn | 20 | 3 | 3972 ± 7 | 31.8 ± 0.0 | 329.3 ± 0.1 | 2.85 ± 0.00 | 2.08 ± 0.06 | 0 | 17 ± 0 |
| HAProxy leastconn | 100 | 3 | 1435 ± 2 | 113.3 ± 0.1 | 368.3 ± 0.2 | 3.15 ± 0.00 | 2.35 ± 0.00 | 0 | 9 ± 0 |
| Python LC | 0 | 3 | 9213 ± 43 | 14.3 ± 0.2 | 305.1 ± 1.1 | 2.33 ± 0.23 | 1.63 ± 0.38 | 0 | 92 ± 1 |
| Python LC | 20 | 3 | 3950 ± 7 | 32.0 ± 0.1 | 329.2 ± 0.2 | 2.33 ± 0.24 | 1.66 ± 0.37 | 0 | 52 ± 2 |
| Python LC | 100 | 3 | 1441 ± 2 | 113.2 ± 0.1 | 368.7 ± 0.4 | 2.39 ± 0.20 | 1.49 ± 0.20 | 0 | 24 ± 0 |
