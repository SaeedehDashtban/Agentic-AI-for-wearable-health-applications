# Module 1 results

Backend: `mock`

| Condition | Key facts correct | Cases fully correct | Unsupported-number lines | LLM calls |
|---|---|---|---|---|
| (a) direct generation | 20/26 (77%) | 2/5 | 11 | 5 |
| (b) decomposed workflow | 26/26 (100%) | 5/5 | 0 | 5 |

Per-case failures:
- (a) direct generation / high_hr_thursday: flag {'type': 'HIGH_HR_EPISODE', 'day': 'Thu'}; max_hr {'value': 150, 'tol': 5}
- (a) direct generation / low_hr_saturday_night: flag {'type': 'LOW_HR_EPISODE', 'day': 'Sat'}
- (a) direct generation / mixed_week: flag {'type': 'HIGH_HR_EPISODE', 'day': 'Sun'}; flag {'type': 'DATA_GAP', 'day': 'Fri'}; max_hr {'value': 155, 'tol': 5}
