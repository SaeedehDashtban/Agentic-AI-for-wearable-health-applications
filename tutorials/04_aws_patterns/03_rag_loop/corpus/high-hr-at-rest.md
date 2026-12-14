# High heart rate at rest (rule R-HR-REST-01)

## What the rule checks
The rule flags a high heart rate at rest when heart rate stays at or above 130 bpm for at least 30 minutes while steps are at most 10 per minute in the same minutes. Dips of at most 2 minutes below the threshold are bridged, so one short dip does not split an episode. The flag type is HIGH_HR_AT_REST and its severity is urgent-review.

## Why it can fire without a cardiac problem
The thresholds are illustrative values tuned on synthetic data and are not clinically validated. A loose chest strap or wrist sensor can produce false high readings, and activity that a wrist device does not count as steps, such as cycling, can look like rest.

## What the report shows
The report shows the window, the mean and maximum heart rate in it, the steps in the same minutes, and the personal resting heart rate of the week. Confidence is lowered when heart-rate coverage in the window is below 90 percent.
