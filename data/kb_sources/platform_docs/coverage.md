# Coverage and wear (metric definition)

## Coverage
Coverage is the percentage of expected one-minute samples that are present, computed per day and per modality from the samples themselves. A day counts as a good day for a modality when its coverage is at least 80 percent.

## Wear periods
A wear period records when a device was put on and taken off. A gap is a stretch of at least 2 hours in which a device has no samples in any of its modalities.

## How coverage affects the analysis
A domain needs at least 4 good days to be analysed for anomalies; otherwise it is reported as having insufficient data. Low coverage inside an episode window lowers the confidence of a flag.
