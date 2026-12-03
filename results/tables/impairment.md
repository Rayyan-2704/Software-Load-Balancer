**Effect of added RTT on the backend link (200 connections, b2 killed mid-run)**

| System | Added RTT ms | Runs | Req/s | p50 ms | p99 ms | Detection s | Re-admission s | Errors | LB CPU % |
|---|---|---|---|---|---|---|---|---|---|
| HAProxy leastconn | 0 | 3 | 11029 ± 18 | 7.7 ± 0.0 | 310.5 ± 0.4 | 2.85 ± 0.00 | 1.85 ± 0.00 | 0 | 17 ± 0 |
| HAProxy leastconn | 20 | 3 | 4112 ± 3 | 31.0 ± 0.0 | 326.2 ± 0.1 | 2.75 ± 0.00 | 2.05 ± 0.00 | 0 | 10 ± 0 |
| HAProxy leastconn | 100 | 3 | 1436 ± 0 | 113.9 ± 0.3 | 368.0 ± 0.1 | 3.15 ± 0.00 | 2.35 ± 0.00 | 0 | 9 ± 0 |
| Python LC | 0 | 3 | 11100 ± 31 | 8.9 ± 0.6 | 308.8 ± 0.6 | 2.29 ± 0.22 | 1.62 ± 0.36 | 0 | 63 ± 1 |
| Python LC | 20 | 3 | 4111 ± 8 | 31.0 ± 0.0 | 326.3 ± 0.3 | 2.31 ± 0.22 | 1.66 ± 0.36 | 0 | 23 ± 0 |
| Python LC | 100 | 3 | 1445 ± 2 | 113.4 ± 0.1 | 367.2 ± 0.0 | 2.37 ± 0.21 | 1.47 ± 0.21 | 0 | 18 ± 0 |
