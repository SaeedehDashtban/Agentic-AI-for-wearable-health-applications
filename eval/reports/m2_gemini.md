# Module 2 results

Backend: `gemini`

| Condition | Key facts correct | Cases fully correct | Unsupported-number lines | LLM calls | API errors |
|---|---|---|---|---|---|
| (a) direct | 26/26 (100%) | 5/5 | 2 | 5 | 0 |
| (a) direct + self-reflection | 19/20 (95%) | 3/4 | 7 | 13 | 1 |
| (a) direct + external feedback | 15/15 (100%) | 3/3 | 0 | 6 | 2 |
| (b) workflow | 25/26 (96%) | 4/5 | 0 | 5 | 0 |
| (b) workflow + self-reflection | 26/26 (100%) | 5/5 | 0 | 10 | 0 |
| (b) workflow + external feedback | 26/26 (100%) | 5/5 | 0 | 5 | 0 |

Per-case failures:
- (a) direct + self-reflection / normal_week: no_flag {'type': 'LOW_HR_EPISODE'}
- (a) direct + self-reflection / mixed_week: ERROR ServerError: 503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand. Spikes in demand 
- (a) direct + external feedback / normal_week: ERROR ServerError: 503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand. Spikes in demand 
- (a) direct + external feedback / high_hr_thursday: ERROR ServerError: 503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand. Spikes in demand 
- (b) workflow / normal_week: disclaimer
