# Low heart rate episode (rule R-HR-LOW-01)

## What the rule checks
The rule flags a low heart rate episode when heart rate stays below 40 bpm for at least 30 minutes. Dips of at most 2 minutes are bridged in the same way as for the high heart rate rule. The flag type is LOW_HR_EPISODE and its severity is review.

## Why it can fire without a problem
The threshold is illustrative and not clinically validated. Signal loss while the device is worn loosely, for example during sleep, can produce low readings that resemble a low heart rate.

## What the report shows
The report shows the window, the minimum and mean heart rate in it, and the threshold used. Confidence is lowered when heart-rate coverage in the window is below 90 percent.
