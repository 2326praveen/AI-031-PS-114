# Decision log

1. Input column names are our assumption until sample data arrives; all parsing stays in loader.py.
2. The loader reports every bad row with file and line, not only the first bad row.
3. Percentile bands are compared with integers so exactly 95.00 cannot drift; the printed value is truncated so 98.999 never shows as 99.00.
4. Each test id is its own cohort, so a re-test needs a different test id.
5. The better attempt decides the waiver and its 15-day window; a result published after enrolment is ignored.
6. Enrolments and events are processed day by day, so clawback and suspensions affect later enrolments.
7. STAR batches take only students with 50% waiver or more; others fill normal batches by earliest start date, then batch id.
8. Viability counts every seated student; a merged-away batch takes no new students or transfers.
9. A merge keeps course, centre and medium, picks the closest start date, and offers a full refund when no seat exists.
10. A merge exit returns every fee and GST paid except late fees, because BR-04 says "in full" (to confirm with mentor).
11. A suspended student stays suspended through a merge, transfer or course change.
12. A course change moves the student to a batch of the new course, or is rejected with nothing billed.
13. Payments cover late fee, exam series, processing, material, tuition, then added charges, so non-refundable money never enters the refund base.
14. New charges go on an instalment that is not past due, so they are never born overdue.
15. Money paid above a downgraded fee is printed as credit due to the student.
16. Referral credit reduces the referrer's next due instalment; unused credit stays pending.
17. The refund clock stays on the first batch, and only a STAR dropout on days 0 to 15 triggers clawback.
18. A dropout with a nil refund stays DROPPED and is not marked REFUNDED.
19. A 4-instalment enrolment after two suspensions is rejected with an error.
20. Billing state is kept in a per-run ledger in fees.py so the shared data classes stay small.
