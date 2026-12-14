# Data gaps and low coverage (rule R-DQ-GAP-01)

## What the rule checks
A data gap is reported when a day has less than 80 percent coverage, or when a device has a gap of at least 2 hours in its wear. Data-quality issues are not anomalies and have no severity; they qualify the findings around them.

## Why it matters for the other flags
A rule cannot fire on minutes that were not recorded, so a gap can hide an episode. The report therefore states the gap next to the domain it affects, and a domain with fewer than 4 good days is marked as having insufficient data.

## What the report shows
The report shows the start and end of the gap, the affected devices and modalities, and the coverage percentage of the day.
