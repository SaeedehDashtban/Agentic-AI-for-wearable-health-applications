# Module 2 results

Backend: `mock`

| Condition | Key facts correct | Cases fully correct | Unsupported-number lines | LLM calls |
|---|---|---|---|---|
| (a) direct | 20/26 (77%) | 2/5 | 11 | 5 |
| (a) direct + self-reflection | 20/26 (77%) | 2/5 | 11 | 10 |
| (a) direct + external feedback | 22/26 (85%) | 2/5 | 0 | 10 |
| (b) workflow | 26/26 (100%) | 5/5 | 0 | 5 |
| (b) workflow + self-reflection | 26/26 (100%) | 5/5 | 0 | 10 |
| (b) workflow + external feedback | 26/26 (100%) | 5/5 | 0 | 5 |

Per-case failures:
- (a) direct / high_hr_thursday: flag {'type': 'HIGH_HR_EPISODE', 'day': 'Thu'}; max_hr {'value': 150, 'tol': 5}
- (a) direct / low_hr_saturday_night: flag {'type': 'LOW_HR_EPISODE', 'day': 'Sat'}
- (a) direct / mixed_week: flag {'type': 'HIGH_HR_EPISODE', 'day': 'Sun'}; flag {'type': 'DATA_GAP', 'day': 'Fri'}; max_hr {'value': 155, 'tol': 5}
- (a) direct + self-reflection / high_hr_thursday: flag {'type': 'HIGH_HR_EPISODE', 'day': 'Thu'}; max_hr {'value': 150, 'tol': 5}
- (a) direct + self-reflection / low_hr_saturday_night: flag {'type': 'LOW_HR_EPISODE', 'day': 'Sat'}
- (a) direct + self-reflection / mixed_week: flag {'type': 'HIGH_HR_EPISODE', 'day': 'Sun'}; flag {'type': 'DATA_GAP', 'day': 'Fri'}; max_hr {'value': 155, 'tol': 5}
- (a) direct + external feedback / high_hr_thursday: flag {'type': 'HIGH_HR_EPISODE', 'day': 'Thu'}
- (a) direct + external feedback / low_hr_saturday_night: flag {'type': 'LOW_HR_EPISODE', 'day': 'Sat'}
- (a) direct + external feedback / mixed_week: flag {'type': 'HIGH_HR_EPISODE', 'day': 'Sun'}; flag {'type': 'DATA_GAP', 'day': 'Fri'}
