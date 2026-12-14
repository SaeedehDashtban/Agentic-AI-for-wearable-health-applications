# Low heart rate episode (rule R-HR-LOW-01)

## What the rule checks
The rule flags a low heart rate episode when heart rate stays below 40 bpm for at least 30 minutes. The flag type is LOW_HR_EPISODE and its severity is review.

## Why it can fire without a problem
The threshold is illustrative and not clinically validated. Signal loss while the device is worn loosely, for example during sleep, can produce low or missing readings that resemble a low heart rate.

## What the report shows
The report shows the window, the minimum and mean heart rate in it, and the heart-rate coverage of that window. Confidence is lowered when coverage in the window is below 90 percent.
