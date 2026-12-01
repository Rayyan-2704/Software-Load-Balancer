**Bandwidth limit (tc tbf) and packet loss on the backend link, 200 connections, no fault**

| System | Condition | Runs | Req/s | p50 ms | p99 ms | Errors | LB CPU % |
|---|---|---|---|---|---|---|---|
| HAProxy leastconn | none | 3 | 10299 ± 185 | 12.9 ± 0.4 | 250.7 ± 0.8 | 0 | 33 ± 0 |
| Python LC | none | 3 | 9711 ± 211 | 15.4 ± 0.4 | 248.0 ± 0.1 | 0 | 90 ± 1 |
| HAProxy leastconn | tbf 50 Mbit/s | 3 | 9006 ± 4 | 15.6 ± 0.1 | 252.2 ± 0.8 | 0 | 36 ± 0 |
| Python LC | tbf 50 Mbit/s | 3 | 8797 ± 125 | 16.3 ± 0.3 | 251.6 ± 0.2 | 0 | 90 ± 1 |
| HAProxy leastconn | tbf 10 Mbit/s | 3 | 1806 ± 0 | 93.1 ± 0.0 | 281.4 ± 0.0 | 0 | 18 ± 0 |
| Python LC | tbf 10 Mbit/s | 3 | 1805 ± 1 | 93.1 ± 0.0 | 281.5 ± 0.1 | 0 | 39 ± 2 |
| HAProxy leastconn | loss 1% per direction | 3 | 8203 ± 51 | 12.9 ± 0.3 | 262.4 ± 0.7 | 0 | 30 ± 0 |
| Python LC | loss 1% per direction | 3 | 8112 ± 118 | 13.5 ± 0.2 | 258.0 ± 0.5 | 0 | 83 ± 2 |
| HAProxy leastconn | loss 2% per direction | 3 | 6669 ± 17 | 12.3 ± 0.1 | 293.6 ± 3.2 | 0 | 26 ± 1 |
| Python LC | loss 2% per direction | 3 | 6482 ± 31 | 13.2 ± 0.4 | 287.6 ± 0.8 | 0 | 80 ± 2 |
