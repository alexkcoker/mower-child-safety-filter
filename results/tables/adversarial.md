**Predictive CBF (1 sensor)**: 169 of 600 random conditions caused harm in at least one of 10 seeds (0 of the harmful random conditions were inside every filter assumption). After shrinking the mildest 4 distinct conditions, 1 reached nominal conditions; their harms are classified in the last column.

| Mildness score | Child motion | Deviations from nominal | Seeds with harm | Classes (nominal only) |
|---|---|---|---|---|
| 0 | chases | (none) | 2/10 | b_perception_told_too_late: 2 |
| 0.138 | dart | blade_stop=1.964, first_visible=14.926 | 7/10 | - |
| 0.164 | falls | blade_stop=2.075 | 1/10 | - |
| 0.214 | dart | blade_stop=2.249 | 2/10 | - |

**Predictive CBF (2 sensors)**: 157 of 600 random conditions caused harm in at least one of 10 seeds (0 of the harmful random conditions were inside every filter assumption). After shrinking the mildest 4 distinct conditions, 1 reached nominal conditions; their harms are classified in the last column.

| Mildness score | Child motion | Deviations from nominal | Seeds with harm | Classes (nominal only) |
|---|---|---|---|---|
| 0 | chases | (none) | 1/10 | b_perception_told_too_late: 1 |
| 0.138 | dart | blade_stop=1.964, first_visible=14.926 | 7/10 | - |
| 0.164 | falls | blade_stop=2.075 | 1/10 | - |
| 0.214 | dart | blade_stop=2.249 | 2/10 | - |

**Within-assumption search (predictive CBF, 1 sensor)**: 2 harms in 3000 random within-assumption trials; classes: {'b_perception_told_too_late': 2}.
