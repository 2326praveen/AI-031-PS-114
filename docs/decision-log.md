# Decision log

1. Input columns are assumed until sample data arrives; all parsing stays in loader.py.
2. Loader reports every bad row at once, with file and line, instead of stopping at the first.
3. Percentile bands are compared with integers so exactly 95.00 cannot drift.
4. Printed percentile is truncated to 2 places so 98.999 never shows as 99.00.
5. Each test id is its own cohort, so a re-test needs a different test id.
6. A result published after the enrolment date does not count for that enrolment.
7. If the better attempt's 15-day window has passed, no waiver applies, even if the other attempt is still inside its window (A12).
8. Unwritten modules are reported as PENDING so the pipeline runs while the team works in parallel.
