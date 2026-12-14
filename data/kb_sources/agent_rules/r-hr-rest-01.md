# High heart rate at rest (rule R-HR-REST-01)

## What the rule checks
The rule flags a high heart rate at rest when heart rate stays at or above 130 bpm for at least 30 minutes and the mean step rate in the same minutes is at most 10 steps per minute. Dips of at most 2 minutes below the threshold are bridged, so one short dip does not split an episode. The flag type is HIGH_HR_AT_REST and its severity is urgent-review.

## When it is not flagged
If the mean step rate in the same minutes is at least 100 steps per minute, the episode is reported as a notable event consistent with exercise and is not flagged. Between 11 and 99 steps per minute it is reported as a notable event during moderate activity. If there is no step data in the window, the flag is still raised with low confidence and the caveat that exercise cannot be ruled out.

## Why it can fire without a cardiac problem
The thresholds are illustrative values tuned on synthetic data and are not clinically validated. A loose sensor can produce false high readings, and activity that a wrist device does not count as steps, such as cycling, can look like rest.

## What the report shows
The report shows the window, the mean and maximum heart rate in it, the mean steps per minute in the same minutes, and the personal resting heart rate of the week. Confidence is lowered when heart-rate or step coverage in the window is below 90 percent.
