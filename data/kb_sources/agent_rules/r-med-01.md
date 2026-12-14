# Missed medication (rule R-MED-01)

## What the rule checks
The rule flags missed medication when at least 2 consecutive scheduled doses have no intake record. The flag type is MISSED_MEDICATION and its severity is review.

## Why it can fire without a missed dose
The absence of an intake record may mean a logging gap rather than a missed dose, so this flag always carries that caveat. The agent cannot tell the two apart from the data it is allowed to read.

## What the report shows
The report lists the scheduled times without a record and the adherence of the week as a percentage of scheduled doses.
