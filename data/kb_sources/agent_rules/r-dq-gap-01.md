# Data gaps and low coverage (rule R-DQ-GAP-01)

## What the rule checks
A data gap is reported when a device has no samples in any of its modalities for at least 2 hours, or when a stream could not be loaded at all. A day whose coverage for a modality is below 80 percent, and that no gap explains, is reported as low coverage. Data-quality issues are not anomalies and have no severity; they qualify the findings around them.

## Why it matters for the other flags
A rule cannot fire on minutes that were not recorded, so a gap can hide an episode. A domain with fewer than 4 good days is marked as having insufficient data and is not analysed for anomalies.

## What the report shows
The report shows the start and end of the gap, the affected device and modalities, the coverage percentage, and the impact on the analysis.
