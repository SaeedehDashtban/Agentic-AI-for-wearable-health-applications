# Module 2 results

Backend: `mock`

| Condition | Key facts correct | Cases fully correct | Unsupported-number lines | LLM calls | API errors | Models used |
|---|---|---|---|---|---|---|
| (a) direct | 20/26 (77%) | 2/5 | 11 | 5 | 0 | mock ×5 |
| (a) direct + self-reflection | 20/26 (77%) | 2/5 | 11 | 10 | 0 | mock ×10 |
| (a) direct + external feedback | 22/26 (85%) | 2/5 | 0 | 10 | 0 | mock ×10 |
| (b) workflow | 26/26 (100%) | 5/5 | 0 | 5 | 0 | mock ×5 |
| (b) workflow + self-reflection | 26/26 (100%) | 5/5 | 0 | 10 | 0 | mock ×10 |
| (b) workflow + external feedback | 26/26 (100%) | 5/5 | 0 | 5 | 0 | mock ×5 |

Per-case detail:
- (a) direct / normal_week: 6/6 facts; model(s): mock
- (a) direct / high_hr_thursday: 3/5 facts; model(s): mock; failed: flag {'type': 'HIGH_HR_EPISODE', 'day': 'Thu'}; max_hr {'value': 150, 'tol': 5}
- (a) direct / low_hr_saturday_night: 4/5 facts; model(s): mock; failed: flag {'type': 'LOW_HR_EPISODE', 'day': 'Sat'}
- (a) direct / data_gap_tuesday: 4/4 facts; model(s): mock
- (a) direct / mixed_week: 3/6 facts; model(s): mock; failed: flag {'type': 'HIGH_HR_EPISODE', 'day': 'Sun'}; flag {'type': 'DATA_GAP', 'day': 'Fri'}; max_hr {'value': 155, 'tol': 5}
- (a) direct + self-reflection / normal_week: 6/6 facts; model(s): mock
- (a) direct + self-reflection / high_hr_thursday: 3/5 facts; model(s): mock; failed: flag {'type': 'HIGH_HR_EPISODE', 'day': 'Thu'}; max_hr {'value': 150, 'tol': 5}
- (a) direct + self-reflection / low_hr_saturday_night: 4/5 facts; model(s): mock; failed: flag {'type': 'LOW_HR_EPISODE', 'day': 'Sat'}
- (a) direct + self-reflection / data_gap_tuesday: 4/4 facts; model(s): mock
- (a) direct + self-reflection / mixed_week: 3/6 facts; model(s): mock; failed: flag {'type': 'HIGH_HR_EPISODE', 'day': 'Sun'}; flag {'type': 'DATA_GAP', 'day': 'Fri'}; max_hr {'value': 155, 'tol': 5}
- (a) direct + external feedback / normal_week: 6/6 facts; model(s): mock
- (a) direct + external feedback / high_hr_thursday: 4/5 facts; model(s): mock; failed: flag {'type': 'HIGH_HR_EPISODE', 'day': 'Thu'}
- (a) direct + external feedback / low_hr_saturday_night: 4/5 facts; model(s): mock; failed: flag {'type': 'LOW_HR_EPISODE', 'day': 'Sat'}
- (a) direct + external feedback / data_gap_tuesday: 4/4 facts; model(s): mock
- (a) direct + external feedback / mixed_week: 4/6 facts; model(s): mock; failed: flag {'type': 'HIGH_HR_EPISODE', 'day': 'Sun'}; flag {'type': 'DATA_GAP', 'day': 'Fri'}
- (b) workflow / normal_week: 6/6 facts; model(s): mock
- (b) workflow / high_hr_thursday: 5/5 facts; model(s): mock
- (b) workflow / low_hr_saturday_night: 5/5 facts; model(s): mock
- (b) workflow / data_gap_tuesday: 4/4 facts; model(s): mock
- (b) workflow / mixed_week: 6/6 facts; model(s): mock
- (b) workflow + self-reflection / normal_week: 6/6 facts; model(s): mock
- (b) workflow + self-reflection / high_hr_thursday: 5/5 facts; model(s): mock
- (b) workflow + self-reflection / low_hr_saturday_night: 5/5 facts; model(s): mock
- (b) workflow + self-reflection / data_gap_tuesday: 4/4 facts; model(s): mock
- (b) workflow + self-reflection / mixed_week: 6/6 facts; model(s): mock
- (b) workflow + external feedback / normal_week: 6/6 facts; model(s): mock
- (b) workflow + external feedback / high_hr_thursday: 5/5 facts; model(s): mock
- (b) workflow + external feedback / low_hr_saturday_night: 5/5 facts; model(s): mock
- (b) workflow + external feedback / data_gap_tuesday: 4/4 facts; model(s): mock
- (b) workflow + external feedback / mixed_week: 6/6 facts; model(s): mock
