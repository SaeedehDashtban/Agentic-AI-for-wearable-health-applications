# Artifact readings (rule R-DQ-ART-01)

## What the rule checks
A data-quality issue is reported when a modality has at least 10 consecutive minutes of samples that the device marked as artifacts. The issue type is DATA_QUALITY_ISSUE.

## What happens to the readings
Readings marked as artifacts are excluded from the analysis, so they cannot trigger or suppress a flag. The report states the affected window so the reader knows which values are missing.
