**Share of requests per backend and load relative to capacity (c=200, before failure)**

| System | b1 share % | b2 share % | b3 share % | b4 share % | b1 load/cap % | b2 load/cap % | b3 load/cap % | b4 load/cap % |
|---|---|---|---|---|---|---|---|---|
| Python RR | 25.0 | 25.0 | 25.2 | 24.8 | 2 | 6 | 25 | 97 |
| Python LC | 66.4 | 25.2 | 6.6 | 1.7 | 59 | 90 | 94 | 98 |
| Python dynamic | 66.0 | 25.7 | 6.6 | 1.7 | 60 | 94 | 96 | 98 |
| Python Thompson | 73.1 | 20.9 | 5.4 | 0.6 | 81 | 92 | 95 | 45 |
| Python IP-hash | 100.0 | 0.0 | 0.0 | 0.0 | 77 | 0 | 0 | 0 |
| HAProxy RR | 25.0 | 25.0 | 25.0 | 25.0 | 2 | 6 | 24 | 98 |
| HAProxy leastconn | 66.7 | 24.7 | 6.8 | 1.8 | 58 | 86 | 95 | 98 |
| HAProxy source | 0.0 | 0.0 | 100.0 | 0.0 | 0 | 0 | 87 | 0 |
| capacity share | 75.3 | 18.8 | 4.7 | 1.2 |  |  |  |  |
