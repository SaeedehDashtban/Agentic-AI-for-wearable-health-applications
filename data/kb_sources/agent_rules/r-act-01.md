# Low activity day (rule R-ACT-01)

## What the rule checks
The rule flags a low activity day when a day's step total is below 30 percent of the personal median daily steps of the week, and that day's step coverage is at least 80 percent. The flag type is LOW_ACTIVITY_DAY and its severity is info.

## When it is not raised
A day with step coverage below 80 percent is not flagged as low activity, because missing data would look like inactivity. Such a day is reported as a data-quality issue instead.

## What the report shows
The report shows the day's step total next to the personal median daily steps.
