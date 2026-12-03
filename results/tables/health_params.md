**Detection time versus health-check parameters (Python LB, process kill)**

| interval s | fall | Runs | Measured detection s | Min | Max | Model range s | Model mean s | Re-admission s | Probes/s to farm |
|---|---|---|---|---|---|---|---|---|---|
| 0.5 | 3 | 3 | 1.40 ± 0.08 | 1.31 | 1.47 | 1.00 - 1.50 | 1.25 | 0.90 ± 0.08 | 8.0 |
| 1.0 | 2 | 3 | 1.29 ± 0.22 | 1.03 | 1.44 | 1.00 - 2.00 | 1.50 | 1.62 ± 0.36 | 4.0 |
| 1.0 | 3 | 3 | 2.27 ± 0.21 | 2.04 | 2.43 | 2.00 - 3.00 | 2.50 | 1.60 ± 0.38 | 4.0 |
| 2.0 | 3 | 3 | 4.73 ± 0.73 | 4.24 | 5.58 | 4.00 - 6.00 | 5.00 | 2.73 ± 0.74 | 2.0 |
