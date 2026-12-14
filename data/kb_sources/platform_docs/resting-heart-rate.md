# Resting heart rate (metric definition)

## How it is computed
A day's resting heart rate is the mean heart rate over the minutes that are both inside a recorded sleep session and inside the night window from 00:00 to 06:00. At least 120 such minutes with at least 80 percent coverage are required; otherwise the day has no resting heart rate rather than a guessed one. If the sleep stream is missing, the whole 00:00 to 06:00 window is used instead.

## Personal baseline
The personal baseline is the median of the daily resting heart rates of the same week. It is computed from the data, never taken from the patient profile.

## Why this method
Counting only asleep minutes avoids inflating the value with awake time during the night window, while keeping the window fixed avoids diluting a genuinely elevated night. The report states which method and how many days were used.
