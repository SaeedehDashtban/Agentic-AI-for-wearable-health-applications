# Poor sleep streak (rule R-SLEEP-01)

## What the rule checks
The rule flags a poor sleep streak when there are at least 3 consecutive nights with less than 5 hours asleep. The flag type is POOR_SLEEP_STREAK and its severity is review.

## Why it can fire without a problem
Sleep is estimated by the wearable, not measured directly, and a device taken off during the night shortens the recorded sleep. The thresholds are illustrative and not clinically validated.

## What the report shows
The report lists the hours asleep for each night of the streak. Confidence is lowered when a night in the streak is missing.
