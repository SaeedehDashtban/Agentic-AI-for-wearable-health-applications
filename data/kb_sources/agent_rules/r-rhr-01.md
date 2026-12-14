# Elevated resting heart rate (rule R-RHR-01)

## What the rule checks
The rule flags an elevated resting heart rate when a day's resting heart rate is at least 10 bpm above the personal baseline. The personal baseline is the median of the daily resting heart rates of the same week. Consecutive elevated days are merged into one flag. The flag type is ELEVATED_RESTING_HR and its severity is review.

## Why it can fire without a problem
The baseline comes from one week only, so a week with few usable nights gives an unstable baseline. The threshold is illustrative and not clinically validated.

## What the report shows
The report lists the resting heart rate of each elevated day next to the personal baseline. Confidence is lowered when night-time heart-rate coverage is below 80 percent.
