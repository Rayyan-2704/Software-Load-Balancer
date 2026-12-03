**Share of requests per backend and load relative to capacity (c=200, before failure)**

| System | b1 share % | b2 share % | b3 share % | b4 share % | b1 load/cap % | b2 load/cap % | b3 load/cap % | b4 load/cap % |
|---|---|---|---|---|---|---|---|---|
| Python RR | 25.0 | 25.0 | 25.2 | 24.7 | 2 | 6 | 25 | 98 |
| Python LC | 60.5 | 29.7 | 7.8 | 2.0 | 46 | 90 | 94 | 97 |
| Python dynamic | 61.8 | 28.9 | 7.5 | 1.9 | 49 | 92 | 96 | 98 |
| Python Thompson | 67.8 | 24.8 | 6.5 | 0.9 | 59 | 86 | 91 | 49 |
| Python IP-hash | 100.0 | 0.0 | 0.0 | 0.0 | 79 | 0 | 0 | 0 |
| HAProxy RR | 25.0 | 25.0 | 25.0 | 25.0 | 2 | 6 | 25 | 99 |
| HAProxy leastconn | 65.5 | 25.6 | 7.1 | 1.9 | 53 | 83 | 92 | 97 |
| HAProxy source | 0.0 | 0.0 | 100.0 | 0.0 | 0 | 0 | 93 | 0 |
| capacity share | 75.3 | 18.8 | 4.7 | 1.2 |  |  |  |  |
