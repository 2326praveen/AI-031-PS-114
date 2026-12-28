# Decision log

1. Input columns are assumed until sample data arrives; all parsing stays in loader.py.
2. Loader reports every bad row at once, with file and line, instead of stopping at the first.
3. Percentile bands are compared with integers so exactly 95.00 cannot drift.
4. Printed percentile is truncated to 2 places so 98.999 never shows as 99.00.
5. Each test id is its own cohort, so a re-test needs a different test id.
6. A result published after the enrolment date does not count for that enrolment.
7. If the better attempt's 15-day window has passed, no waiver applies, even if the other attempt is still inside its window (A12).
8. Unwritten modules are reported as PENDING so the pipeline runs while the team works in parallel.
9. M3 billing state lives in a weakref-cleaned ledger keyed by id(data) so unhashable Data stays untouched alongside models.py and loader.py.
10. FeeStatement.tuition_net stores billed tuition after the plan 1 discount so invoice totals and refund bases stay consistent; pre-plan net tuition stays in FeeBreakdown.
11. Payments allocate to late fee first, then exam, processing, material, and tuition (plus each component's GST) so non-refundable fees never leak into the refund base.
12. Late fees accrue up to the payment date before checking day-30 dues; clearing all instalments >= 30 days overdue lifts suspension.
13. Suspension count increments on each CONFIRMED -> SUSPENDED transition (not repeatedly per day or per extra overdue instalment while already suspended).
14. Referral credit (Rs 5,000) reduces the referrer's next due instalment (tuition downward, pro-rata GST) so refunds never exceed cash actually paid; unused credit stays pending.
15. Merge-notified exit within 7 days refunds 100% of tuition paid (plus unopened material) with no STAR waiver clawback.
16. Enrolments dropped with a Rs 0.00 refund stay DROPPED instead of transitioning to REFUNDED.
17. Refund clock preserves the first recorded batch_id (A9), and clawback sets waiver_forfeited_until to dropout date + 365 days only for days 0..15 of a STAR batch (A11).
18. Course-change GST deltas are derived from recomputed total tuition GST so rounding never drifts across changes.
19. New charges (upgrade, transfer fee, downgrade penalty) go on the next instalment not yet due, or a new one due that day, so they are never born overdue.
20. Money already paid above a downgraded fee is printed as credit due to the student.
21. A merge exit returns every fee and GST paid except late fees, because BR-04 says "in full" (replaces the tuition-and-material part of note 15; confirm with mentor).
22. Enrolments are processed day by day, so a clawback or second suspension affects the waiver, seat and plan of later enrolments.
23. A 4-instalment enrolment after two suspensions is rejected with an error.
24. Batch allocation is deterministic by earliest start date, then batch ID; STAR students use STAR batches only when capacity is available.
25. Below-50% waiver students do not occupy STAR batches; a full STAR match falls back to an earliest-starting normal batch.
26. Viability counts CONFIRMED, SUSPENDED and MERGE_NOTIFIED seats; fewer than 20 at exactly 7 days before start triggers merge.
27. Merge targets have the same course, centre and medium, prefer the closest start date, use earlier date on ties, and then batch ID.
28. Enrolments with no merge target are kept in MERGE_NOTIFIED and offered a full-refund exit.
29. A course change moves the student to a batch of the new course (same centre, medium, timing); with no seat it is rejected and nothing is billed.
30. A merged-away batch takes no new students or transfers.
31. Merge and transfer never put a student below 50% waiver into a STAR batch.
32. A suspended student stays suspended through a merge or transfer.
33. Seven days after a merge notice the student is CONFIRMED again.
