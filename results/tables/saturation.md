**Proxy capacity with zero backend delay (single thread/core)**

| System | Conn. | Runs | Req/s | p50 ms | p99 ms | LB CPU % | Req/s per CPU-core |
|---|---|---|---|---|---|---|---|
| HAProxy leastconn | 50 | 3 | 25590 ± 538 | 1.63 ± 0.03 | 4.7 ± 0.2 | 64 ± 1 | 40245 |
| Python LC | 50 | 3 | 14112 ± 668 | 3.35 ± 0.09 | 6.7 ± 0.5 | 97 ± 0 | 14493 |
| HAProxy leastconn | 200 | 3 | 29764 ± 441 | 5.33 ± 0.04 | 13.7 ± 0.9 | 73 ± 1 | 40703 |
| Python LC | 200 | 3 | 12834 ± 649 | 14.63 ± 0.81 | 26.0 ± 1.1 | 98 ± 1 | 13159 |
| HAProxy leastconn | 500 | 3 | 28159 ± 825 | 14.27 ± 0.27 | 37.2 ± 2.1 | 73 ± 6 | 38413 |
| Python LC | 500 | 3 | 13001 ± 727 | 36.14 ± 1.53 | 65.8 ± 3.7 | 98 ± 0 | 13320 |
