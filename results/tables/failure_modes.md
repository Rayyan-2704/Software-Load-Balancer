**Failure behaviour: one backend killed / frozen / blackholed (100 connections)**

| System | Failure | Runs | Detection s | Re-admission s | Client errors | p99 ms | Max latency ms | LB retries | Req/s before | Req/s during outage |
|---|---|---|---|---|---|---|---|---|---|---|
| HAProxy leastconn | kill | 3 | 2.85 ± 0.00 | 1.85 ± 0.00 | 0 | 165 ± 0 | 212 ± 1 | 17284 ± 300 | 7081 ± 9 | 7282 ± 70 |
| Python LC | kill | 3 | 2.27 ± 0.21 | 1.60 ± 0.38 | 0 | 163 ± 0 | 218 ± 6 | 12014 ± 1246 | 7191 ± 9 | 6111 ± 31 |
| HAProxy leastconn | freeze | 3 | 5.85 ± 0.00 | 1.85 ± 0.00 | 0 | 4097 ± 2 | 5186 ± 8 | 100 ± 0 | 7085 ± 14 | 4801 ± 13 |
| Python LC | freeze | 3 | 3.29 ± 0.22 | 0.29 ± 0.22 | 0 | 3140 ± 4 | 5188 ± 19 | 25 ± 0 | 7192 ± 1 | 5791 ± 23 |
| HAProxy leastconn | blackhole | 3 | 5.75 ± 0.00 | 1.85 ± 0.00 | 0 | 3136 ± 16 | 5162 ± 20 | 75 ± 0 | 7096 ± 10 | 5188 ± 13 |
| Python LC | blackhole | 3 | 3.29 ± 0.23 | 1.29 ± 0.23 | 0 | 3136 ± 4 | 5184 ± 12 | 25 ± 0 | 7137 ± 23 | 5760 ± 1 |
