**Failure behaviour: one backend killed / frozen / blackholed (100 connections)**

| System | Failure | Runs | Detection s | Re-admission s | Client errors | p99 ms | Max latency ms | LB retries | Req/s before | Req/s during outage |
|---|---|---|---|---|---|---|---|---|---|---|
| HAProxy leastconn | kill | 3 | 2.82 ± 0.06 | 1.85 ± 0.00 | 0 | 165 ± 0 | 225 ± 16 | 15356 ± 132 | 6814 ± 6 | 7143 ± 31 |
| Python LC | kill | 3 | 2.29 ± 0.21 | 1.62 ± 0.38 | 0 | 164 ± 0 | 213 ± 2 | 9186 ± 1134 | 6583 ± 90 | 5311 ± 37 |
| HAProxy leastconn | freeze | 3 | 5.82 ± 0.06 | 1.85 ± 0.00 | 0 | 4092 ± 7 | 5196 ± 6 | 100 ± 0 | 6817 ± 33 | 4949 ± 18 |
| Python LC | freeze | 3 | 3.30 ± 0.21 | 0.31 ± 0.21 | 0 | 3137 ± 17 | 5161 ± 11 | 25 ± 0 | 6568 ± 53 | 5142 ± 10 |
| HAProxy leastconn | blackhole | 3 | 5.78 ± 0.06 | 1.85 ± 0.00 | 0 | 3139 ± 6 | 5174 ± 13 | 75 ± 0 | 6769 ± 51 | 5270 ± 20 |
| Python LC | blackhole | 3 | 3.31 ± 0.21 | 1.32 ± 0.21 | 0 | 3122 ± 7 | 5159 ± 18 | 25 ± 0 | 6600 ± 31 | 5153 ± 18 |
