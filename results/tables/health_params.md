**Detection time versus health-check parameters (Python LB, process kill)**

| interval s | fall | Runs | Measured detection s | Min | Max | Model range s | Model mean s | Re-admission s | Probes/s to farm |
|---|---|---|---|---|---|---|---|---|---|
| 0.5 | 3 | 3 | 1.40 ± 0.10 | 1.29 | 1.48 | 1.00 - 1.50 | 1.25 | 0.90 ± 0.10 | 8.0 |
| 1.0 | 2 | 3 | 1.26 ± 0.19 | 1.04 | 1.38 | 1.00 - 2.00 | 1.50 | 1.60 ± 0.39 | 4.0 |
| 1.0 | 3 | 3 | 2.29 ± 0.21 | 2.06 | 2.46 | 2.00 - 3.00 | 2.50 | 1.62 ± 0.38 | 4.0 |
| 2.0 | 3 | 3 | 4.75 ± 0.74 | 4.23 | 5.60 | 4.00 - 6.00 | 5.00 | 2.74 ± 0.75 | 2.0 |
