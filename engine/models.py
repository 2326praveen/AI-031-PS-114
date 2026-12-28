"""Shared data classes (design section 3) and enrolment states (section 4).

Shared file: tell the other two members before changing it.
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum


class Status(Enum):
    APPLIED = "APPLIED"
    REJECTED = "REJECTED"
    WAITLISTED = "WAITLISTED"
    CONFIRMED = "CONFIRMED"
    MERGE_NOTIFIED = "MERGE_NOTIFIED"
    SUSPENDED = "SUSPENDED"
    DROPPED = "DROPPED"
    REFUNDED = "REFUNDED"


_ALLOWED = {
    Status.APPLIED: {Status.REJECTED, Status.CONFIRMED, Status.WAITLISTED},
    Status.WAITLISTED: {Status.CONFIRMED, Status.DROPPED},
    Status.CONFIRMED: {Status.MERGE_NOTIFIED, Status.SUSPENDED, Status.DROPPED},
    Status.MERGE_NOTIFIED: {Status.CONFIRMED, Status.DROPPED},
    Status.SUSPENDED: {Status.CONFIRMED, Status.DROPPED},
    Status.DROPPED: {Status.REFUNDED},
    Status.REFUNDED: set(),
    Status.REJECTED: set(),
}


class TransitionError(ValueError):
    pass


@dataclass(frozen=True)
class Course:
    code: str
    name: str
    tuition: Decimal


@dataclass(frozen=True)
class Centre:
    id: str
    name: str


@dataclass(frozen=True)
class Batch:
    id: str
    course: str
    centre: str
    medium: str
    timing: str
    start_date: date
    capacity: int
    is_star: bool


@dataclass
class Student:
    id: str
    name: str
    sibling_of: str | None = None
    referrer_id: str | None = None
    suspension_count: int = 0
    waiver_forfeited_until: date | None = None  # set by refunds (BR-08), read by waiver


@dataclass(frozen=True)
class TestAttempt:
    __test__ = False  # not a pytest class

    test_id: str
    student_id: str
    result_date: date
    answers: tuple[str, ...]  # one per question in key order; "" = unattempted


@dataclass
class Enrolment:
    id: str
    student_id: str
    course: str
    centre: str
    medium: str
    timing: str
    enrol_date: date
    plan: int
    waiver_pct: int = 0
    batch_id: str | None = None
    status: Status = Status.APPLIED
    free_transfer_used: bool = False  # BR-09

    def move_to(self, new: Status) -> None:
        if new not in _ALLOWED[self.status]:
            raise TransitionError(
                f"enrolment {self.id}: {self.status.value} -> {new.value} is not allowed")
        self.status = new


@dataclass
class Instalment:
    seq: int
    due_date: date
    amount: Decimal
    paid: Decimal = Decimal("0.00")
    late_fee: Decimal = Decimal("0.00")


@dataclass
class FeeStatement:
    enrolment_id: str
    tuition_net: Decimal
    material: Decimal
    exam_fee: Decimal
    gst: Decimal
    total: Decimal
    instalments: list[Instalment] = field(default_factory=list)


@dataclass
class RefundOrder:
    enrolment_id: str
    request_date: date
    rate: int
    base: Decimal
    gst: Decimal
    amount: Decimal


@dataclass(frozen=True)
class Event:
    on: date
    kind: str
    enrolment_id: str
    args: tuple[str, ...]
    line: int
