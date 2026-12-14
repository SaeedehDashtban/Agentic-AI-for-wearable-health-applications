# Stress episode (rule R-STRESS-01)

## What the rule checks
The rule flags a stress episode when electrodermal activity (EDA) stays at least 2 microsiemens above the personal baseline for at least 20 minutes, while heart rate is at least 15 bpm above its baseline and the mean step rate is at most 10 steps per minute. The flag type is STRESS_EPISODE and its severity is review.

## Why it can fire without stress
EDA also rises with heat and with changes in skin contact of the sensor, and the label "stress episode" describes a signal pattern, not a psychological state. The thresholds are illustrative and not clinically validated.

## What the report shows
The report shows the window, the EDA rise above baseline, and the heart rate and steps in the same minutes. Confidence is lowered when EDA coverage in the window is below 90 percent.
