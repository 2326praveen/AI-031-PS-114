# AI-031 · PS-114: Week 1 Design Document

**Coaching Institute Batch Allocation, Scholarship Test and Refund Policy Engine**

| Register no. | Member | Section |
|---|---|---|
| 2462060 | Darain Brit A | 6BTCSAIML A |
| 2462063 | Devananda Vaniyan Surendran | 6BTCSAIML A |
| 2462066 | Duggempudi Praveen Kumar Reddy | 6BTCSAIML A |

**Language:** Python 3.10+ (fixed for the whole project). **Tests:** pytest. **Interface:** command files in, printed reports out; no UI.

## 1. Scope

The engine loads courses, centres and batches; scores scholarship tests and awards fee waivers; allocates students to batches; bills fees and instalments; processes payment, transfer, upgrade, merge, dropout and refund events; and prints allocation lists, fee statements and refund orders. The same input files must always produce the same output.

## 2. Glossary

| Term | Meaning |
|---|---|
| Course | A programme with a fixed tuition fee, for example JEE 2-year |
| Centre | A physical location that runs batches |
| Batch | A class of one course at one centre, with medium, timing, start date, capacity and type |
| STAR batch | A batch reserved for students with a high scholarship waiver |
| Cohort | All candidates who sat the same test; percentile is computed within it |
| Section cut-off | Minimum 30% of a section's maximum marks |
| Percentile | 100 × (candidates scoring less than or equal to the student) ÷ (cohort size) |
| Waiver | Scholarship discount on tuition only |
| Net tuition | Tuition after waiver and sibling discount, before plan discount and GST |
| Enrolment | A student's admission to a course; the main entity of the system |
| Waitlist | Ordered queue of students whose matching batches are all full |
| Viability check | Check 7 days before start that a batch has at least 20 confirmed students |
| Merge | Moving students of a non-viable batch into another batch |
| Instalment | One scheduled part of the fee with a due date |
| Suspension | Loss of test access at 30 days overdue |
| Refund clock | Days counted from the batch start date to the refund request |
| Clawback | Loss of waiver value caused by an early dropout from a STAR batch |

## 3. Class diagram

```mermaid
classDiagram
direction TB
class Centre { id; name }
class Course { code; name; tuition }
class Batch { id; medium; timing; start_date; capacity; is_star }
class Student { id; name; sibling_of; referrer_id; suspension_count }
class TestAttempt { test_id; answers; result_date; attempt_no }
class ScoreResult { section_scores; total; percentile; waiver_pct }
class Enrolment { id; status; enrol_date; waiver_pct; plan }
class FeeStatement { tuition_net; material; exam_fee; gst; total }
class Instalment { seq; due_date; amount; paid; late_fee }
class RefundOrder { request_date; rate; base; gst; amount }
Centre "1" --> "*" Batch
Course "1" --> "*" Batch
Student "1" --> "0..2" TestAttempt
TestAttempt "1" --> "1" ScoreResult
Student "1" --> "*" Enrolment
Batch "1" --> "*" Enrolment
Enrolment "1" --> "1" FeeStatement
FeeStatement "1" --> "1..4" Instalment
Enrolment "1" --> "0..1" RefundOrder
```

### Services (business logic, kept apart from the data classes)

| Service | Responsibility | Rules |
|---|---|---|
| Loader / Validator | Read CSV and command files; reject bad rows with line numbers | input checks |
| Scorer | Marks, section cut-offs, cohort percentile | BR-01 |
| WaiverPolicy | Waiver band, cap, enrolment window, re-test | BR-01, BR-02 |
| Allocator | Batch filter, STAR rule, capacity, waitlist, merge | BR-03, BR-04 |
| TransferService | Transfer, upgrade, downgrade | BR-09, BR-10 |
| FeeCalculator | Fees, discounts, GST, instalment schedule, referral credit | BR-05, BR-11 |
| LateFeePolicy | Late fee and suspension | BR-06 |
| RefundPolicy | Refund ladder, waiver-adjusted base, clawback | BR-07, BR-08 |
| CommandProcessor | Apply events in order, following the precedence rule | BR-12 |
| ReportPrinter | Allocation lists, fee statements, refund orders | output |

## 4. State diagram: Enrolment

```mermaid
stateDiagram-v2
[*] --> APPLIED: ENROL
APPLIED --> REJECTED: invalid data
APPLIED --> CONFIRMED: seat available
APPLIED --> WAITLISTED: all matching batches full
WAITLISTED --> CONFIRMED: seat frees
CONFIRMED --> MERGE_NOTIFIED: batch not viable
MERGE_NOTIFIED --> CONFIRMED: 7 days pass
CONFIRMED --> SUSPENDED: 30 days overdue
SUSPENDED --> CONFIRMED: dues paid
CONFIRMED --> DROPPED: DROPOUT
WAITLISTED --> DROPPED: DROPOUT
SUSPENDED --> DROPPED: DROPOUT
MERGE_NOTIFIED --> DROPPED: full-refund exit
DROPPED --> REFUNDED: refund order issued
```

Transfer, upgrade and payment leave the enrolment in CONFIRMED. DROPPED stays final when the refund is nil. Any event not shown for a state is rejected with an error message.

## 5. Business-rule register

| ID | Rule | Owner |
|---|---|---|
| BR-01 | **Scoring:** +4 correct, −1 wrong, 0 unattempted. Cut-off 30% per section. Percentile within cohort: ≥99 → 90% waiver; 95–98.99 → 75%; 90–94.99 → 50%; 80–89.99 → 25%; else 0. Failing any section cut-off caps the waiver at 25%. | Darain |
| BR-02 | **Waiver scope:** tuition only. Forfeited if not enrolled within 15 days of result. One re-test; the better of the two waivers applies. | Darain |
| BR-03 | **Allocation:** filter by course, centre, medium, timing. Waiver ≥50% goes to STAR batches if available; otherwise earliest start date first. Capacity 60. Waitlist when all matching batches are full. | Devananda |
| BR-04 | **Viability:** fewer than 20 confirmed 7 days before start → merge into nearest batch at same centre and medium. Merged students may take a full refund within 7 days of notice. | Devananda |
| BR-05 | **Fees:** course fee per course (for example JEE 2-year Rs 2,40,000; NEET 1-year Rs 1,50,000; FOUNDATION Rs 90,000); material Rs 12,000; exam series Rs 8,000; GST 18% on all. Plans: 1 (5% off tuition), 2 (days 0/60), 4 (days 0/60/120/180, Rs 2,000 processing fee). | Praveen |
| BR-06 | **Late instalment:** 10-day grace, then Rs 100/day up to Rs 3,000. Tests suspended at 30 days overdue. Suspended twice → 4-instalment option lost. | Praveen |
| BR-07 | **Refund ladder from batch start:** before start 90% of tuition paid; days 0–15: 75%; 16–30: 50%; 31–60: 25%; after 60: nil. Material refundable only if unopened and within 15 days. GST refunded proportionally. | Praveen |
| BR-08 | **Waiver clawback:** refund is on fee actually paid, so base is net tuition after waiver. A STAR student dropping within 15 days also forfeits waiver value on any enrolment in the next 1 year. | Praveen |
| BR-09 | **Transfer:** free once within same centre and course; different centre costs Rs 2,500. Neither refund clock nor instalment dates reset. | Devananda |
| BR-10 | **Upgrade:** difference billed, waiver percentage carries over. Downgrade only before batch start, with 10% of the difference charged. | Devananda |
| BR-11 | **Sibling and referral:** sibling 10% on tuition; referral Rs 5,000 credit to referrer after referred student pays 2nd instalment. Sibling and waiver add up, capped at 90%. | Praveen |
| BR-12 | **Precedence:** scoring and cut-offs → waiver band → enrolment window → batch filter and STAR rule → capacity → fees (waiver, sibling, cap) → plan discount → instalments. | Darain |

## 6. Module ownership

| Module | Owner | Contents | Rules |
|---|---|---|---|
| M1 Intake and scholarship | Darain Brit A | loaders, validation, scoring, percentile, waiver, command processor | BR-01, 02, 12 |
| M2 Batches | Devananda Vaniyan Surendran | allocation, waitlist, merge, transfer, upgrade, allocation lists | BR-03, 04, 09, 10 |
| M3 Money | Duggempudi Praveen Kumar Reddy | fees, instalments, late fee, sibling, referral, refunds, fee statements, refund orders | BR-05, 06, 07, 08, 11 |

Each owner writes the unit tests for their rules and commits their own work. All three review changes to the shared data classes.

## 7. Edge cases and intended outcomes

| Edge case | Outcome |
|---|---|
| Percentile exactly 95.00 | 75% waiver |
| Section score exactly 30% | Passes the cut-off |
| Enrolment on 15th day after result | Waiver applies; day 16 forfeits it |
| STAR batch full for a 75% student | Earliest-starting non-STAR match; waitlist only if all are full |
| Exactly 20 confirmed at 7-day mark | Batch is viable; no merge |
| Refund request on 15th day after start | 75% |
| 90% waiver plus 10% sibling | Capped at 90% |
| Payment on the day overdue reaches 30 | Payment applied first; if dues are cleared, no suspension |

## 8. Assumptions (to be confirmed by the mentor)

The brief does not settle these points. We will follow the assumption below unless told otherwise.

| No. | Question | Assumption |
|---|---|---|
| A1 | Percentile formula | "Less than or equal" definition in the glossary; compared with integer arithmetic, no rounding. Whole cohort counts, including cut-off failures. |
| A2 | How is a payment split between tuition and other fees? | Material, exam series and processing fee are billed in instalment 1; tuition is split equally across instalments. |
| A3 | Refundability of exam series, processing, transfer and late fees | Non-refundable. |
| A4 | GST on processing and transfer fees; on late fee | 18% on processing and transfer fees; none on late fee. |
| A5 | Late-fee day count | Day 11 overdue is the first Rs 100; cap of Rs 3,000 is per instalment. |
| A6 | May students below 50% waiver take STAR seats? | No. |
| A7 | Processing order when students compete for a seat | Enrolment date, then student ID. Batch ties broken by batch ID. |
| A8 | "Nearest batch" for a merge | Same course, centre and medium; closest start date; earlier date on a tie; must have seats. If none exists, offer a full refund. |
| A9 | Refund clock after a merge | Stays on the original batch start date. |
| A10 | Second transfer within the same centre | Charged Rs 2,500. |
| A11 | Dropout while waitlisted or before start | 90% of tuition paid; clawback applies only for days 0–15 after start. |
| A12 | 15-day window after a re-test | Counted from the result date of the attempt whose waiver applies. |
| A13 | Referred student on the 1-instalment plan | No referral credit, as there is no 2nd instalment. Credit reduces the referrer's next due instalment. |
| A14 | Money rounding | Decimal type, half-up to the paisa; last instalment absorbs the remainder. |

## 9. Worked examples

**Percentile.** Cohort of 200; 190 candidates score less than or equal to the student. Percentile = 100 × 190 ÷ 200 = 95.00, so the waiver is 75%.

**Refund on waiver-adjusted tuition.** JEE 2-year, 50% waiver, plan 2. Net tuition Rs 1,20,000; only instalment 1 paid, so tuition paid is Rs 60,000. Dropout on day 15 after start: refund = 75% × 60,000 = Rs 45,000, plus GST Rs 8,100, total Rs 53,100.
