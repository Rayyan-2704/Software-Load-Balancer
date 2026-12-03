**Proxy capacity with zero backend delay (single thread/core)**

| System | Conn. | Runs | Req/s | p50 ms | p99 ms | LB CPU % | Req/s per CPU-core |
|---|---|---|---|---|---|---|---|
| HAProxy leastconn | 50 | 3 | 35649 ± 126 | 1.23 ± 0.01 | 3.0 ± 0.1 | 46 ± 0 | 76887 |
| Python LC | 50 | 3 | 18870 ± 53 | 2.55 ± 0.01 | 4.6 ± 0.0 | 89 ± 0 | 21247 |
| HAProxy leastconn | 200 | 3 | 33975 ± 750 | 4.80 ± 0.12 | 13.2 ± 0.2 | 51 ± 1 | 66942 |
| Python LC | 200 | 3 | 18501 ± 121 | 10.58 ± 0.04 | 14.0 ± 0.1 | 88 ± 0 | 21008 |
| HAProxy leastconn | 500 | 3 | 27137 ± 1097 | 16.17 ± 0.10 | 37.4 ± 1.4 | 54 ± 1 | 50606 |
| Python LC | 500 | 3 | 15344 ± 118 | 32.00 ± 0.42 | 41.8 ± 3.5 | 87 ± 0 | 17623 |
