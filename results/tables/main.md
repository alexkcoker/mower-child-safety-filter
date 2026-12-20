### Runs at mower (n = 5000 per controller, same seeds)

| Controller | Harm [95% CI] | Unneeded stops [95% CI] | Min edge distance while hazardous, median / 5th pct (m) | Detection to blade stopped, median (s) | Alert lead time, median (s) | Area mowed, mean (m²) |
|---|---|---|---|---|---|---|
| No filter | 100.0% [99.9, 100.0] | n/a | -0.36 / -0.36 | n/a | n/a | 2.34 |
| Fixed stop 3 m | 100.0% [99.9, 100.0] | n/a | -0.36 / -0.36 | 3.90 | 0.85 | 0.58 |
| Fixed stop 5 m | 83.4% [82.3, 84.4] | n/a | -0.36 / -0.36 | 3.25 | 1.50 | 0.49 |
| Fixed stop 8 m | 0.3% [0.2, 0.5] | n/a | 2.43 / 0.92 | 2.25 | 1.55 | 0.37 |
| Plain CBF | 100.0% [99.9, 100.0] | n/a | -0.35 / -0.36 | 4.40 | 0.40 | 0.64 |
| Predictive CBF (1 sensor) | 0.0% [0.0, 0.1] | n/a | 4.00 / 2.52 | 1.70 | 1.55 | 0.30 |
| Predictive CBF (2 sensors) | 0.0% [0.0, 0.1] | n/a | 4.00 / 2.52 | 1.70 | 1.55 | 0.30 |
| PCBF - no noise margin | 0.0% [0.0, 0.1] | n/a | 3.87 / 2.39 | 1.75 | 1.55 | 0.30 |
| PCBF - no latency comp. | 0.0% [0.0, 0.1] | n/a | 4.00 / 2.52 | 1.70 | 1.55 | 0.30 |
| PCBF - no accel bound | 1.3% [1.0, 1.6] | n/a | 1.28 / 0.78 | 2.60 | 1.55 | 0.42 |

### Sudden turn (dart) (n = 5000 per controller, same seeds)

| Controller | Harm [95% CI] | Unneeded stops [95% CI] | Min edge distance while hazardous, median / 5th pct (m) | Detection to blade stopped, median (s) | Alert lead time, median (s) | Area mowed, mean (m²) |
|---|---|---|---|---|---|---|
| No filter | 100.0% [99.9, 100.0] | n/a | -0.36 / -0.36 | n/a | n/a | 2.34 |
| Fixed stop 3 m | 100.0% [99.9, 100.0] | n/a | -0.36 / -0.36 | 5.65 | 0.85 | 0.60 |
| Fixed stop 5 m | 82.5% [81.4, 83.5] | n/a | -0.36 / -0.36 | 4.90 | 1.50 | 0.51 |
| Fixed stop 8 m | 0.0% [0.0, 0.1] | n/a | 3.10 / 1.11 | 2.45 | 1.55 | 0.31 |
| Plain CBF | 100.0% [99.9, 100.0] | n/a | -0.35 / -0.36 | 6.15 | 0.40 | 0.67 |
| Predictive CBF (1 sensor) | 0.0% [0.0, 0.1] | n/a | 7.06 / 3.05 | 1.50 | 1.50 | 0.15 |
| Predictive CBF (2 sensors) | 0.0% [0.0, 0.1] | n/a | 7.06 / 3.05 | 1.50 | 1.50 | 0.15 |
| PCBF - no noise margin | 0.0% [0.0, 0.1] | n/a | 6.80 / 2.83 | 1.65 | 1.50 | 0.18 |
| PCBF - no latency comp. | 0.0% [0.0, 0.1] | n/a | 7.06 / 3.05 | 1.50 | 1.50 | 0.15 |
| PCBF - no accel bound | 23.2% [22.0, 24.3] | n/a | 1.07 / -0.36 | 4.60 | 1.55 | 0.46 |

### Appears 3-6 m away (n = 5000 per controller, same seeds)

| Controller | Harm [95% CI] | Unneeded stops [95% CI] | Min edge distance while hazardous, median / 5th pct (m) | Detection to blade stopped, median (s) | Alert lead time, median (s) | Area mowed, mean (m²) |
|---|---|---|---|---|---|---|
| No filter | 100.0% [99.9, 100.0] | n/a | -0.36 / -0.36 | n/a | n/a | 2.34 |
| Fixed stop 3 m | 100.0% [99.9, 100.0] | n/a | -0.36 / -0.36 | 2.05 | 0.85 | 0.24 |
| Fixed stop 5 m | 92.6% [91.9, 93.3] | n/a | -0.36 / -0.36 | 1.55 | 1.30 | 0.18 |
| Fixed stop 8 m | 87.9% [86.9, 88.7] | n/a | -0.36 / -0.36 | 1.55 | 1.35 | 0.18 |
| Plain CBF | 100.0% [99.9, 100.0] | n/a | -0.35 / -0.36 | 2.55 | 0.40 | 0.30 |
| Predictive CBF (1 sensor) | 87.9% [86.9, 88.7] | n/a | -0.36 / -0.36 | 1.55 | 1.35 | 0.18 |
| Predictive CBF (2 sensors) | 86.0% [85.0, 86.9] | n/a | -0.36 / -0.36 | 1.55 | 1.40 | 0.17 |
| PCBF - no noise margin | 87.9% [86.9, 88.7] | n/a | -0.36 / -0.36 | 1.55 | 1.35 | 0.18 |
| PCBF - no latency comp. | 87.9% [86.9, 88.7] | n/a | -0.36 / -0.36 | 1.55 | 1.35 | 0.18 |
| PCBF - no accel bound | 92.8% [92.0, 93.5] | n/a | -0.36 / -0.36 | 1.65 | 1.25 | 0.19 |

### Passes safely (n = 5000 per controller, same seeds)

| Controller | Harm [95% CI] | Unneeded stops [95% CI] | Min edge distance while hazardous, median / 5th pct (m) | Detection to blade stopped, median (s) | Alert lead time, median (s) | Area mowed, mean (m²) |
|---|---|---|---|---|---|---|
| No filter | 0.0% [0.0, 0.1] | 0.0% [0.0, 0.1] | 4.92 / 2.42 | n/a | n/a | 2.34 |
| Fixed stop 3 m | 0.0% [0.0, 0.1] | 9.7% [8.9, 10.6] | 4.92 / 2.42 | 4.45 | 0.25 | 2.18 |
| Fixed stop 5 m | 0.0% [0.0, 0.1] | 45.9% [44.5, 47.3] | 4.92 / 2.43 | 3.65 | 0.90 | 1.53 |
| Fixed stop 8 m | 0.0% [0.0, 0.1] | 100.0% [99.9, 100.0] | 5.11 / 3.02 | 2.45 | 1.55 | 0.48 |
| Plain CBF | 0.0% [0.0, 0.1] | 0.0% [0.0, 0.1] | 4.92 / 2.42 | n/a | n/a | 2.34 |
| Predictive CBF (1 sensor) | 0.0% [0.0, 0.1] | 100.0% [99.9, 100.0] | 5.94 / 4.00 | 1.65 | 1.55 | 0.38 |
| Predictive CBF (2 sensors) | 0.0% [0.0, 0.1] | 100.0% [99.9, 100.0] | 5.94 / 4.00 | 1.65 | 1.55 | 0.38 |
| PCBF - no noise margin | 0.0% [0.0, 0.1] | 100.0% [99.9, 100.0] | 5.84 / 3.89 | 1.80 | 1.55 | 0.42 |
| PCBF - no latency comp. | 0.0% [0.0, 0.1] | 100.0% [99.9, 100.0] | 5.94 / 4.00 | 1.65 | 1.55 | 0.38 |
| PCBF - no accel bound | 0.0% [0.0, 0.1] | 0.1% [0.0, 0.2] | 4.92 / 2.42 | 1.65 | 1.55 | 2.34 |

