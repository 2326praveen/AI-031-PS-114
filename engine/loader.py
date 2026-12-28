"""Owner: Darain. Load and validate input files.

The mentor's sample data has not arrived, so these column names are our assumption.
All parsing lives in this file so only it changes when the real format is known.
"""
import csv
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .models import Batch, Centre, Course, Enrolment, Event, Student, TestAttempt
from .money import money

EVENT_ARGS = {"PAYMENT": 1, "TRANSFER": 1, "UPGRADE": 1, "DOWNGRADE": 1, "DROPOUT": 1}
PLANS = (1, 2, 4)


class LoadError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("\n".join(errors))
        self.errors = errors


@dataclass
class Data:
    courses: dict = field(default_factory=dict)
    centres: dict = field(default_factory=dict)
    batches: dict = field(default_factory=dict)
    students: dict = field(default_factory=dict)
    answer_key: dict = field(default_factory=dict)  # test_id -> [(section, answer)]
    attempts: list = field(default_factory=list)
    enrolments: list = field(default_factory=list)
    events: list = field(default_factory=list)
    closed_batches: set = field(default_factory=set)  # merged away (BR-04)


def _rows(folder: Path, name: str, columns: tuple, errors: list):
    path = folder / name
    if not path.is_file():
        errors.append(f"{name}: file not found")
        return
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in columns if c not in (reader.fieldnames or [])]
        if missing:
            errors.append(f"{name}:1: missing columns {', '.join(missing)}")
            return
        for row in reader:
            yield reader.line_num, {c: (row[c] or "").strip() for c in columns}


def _each(folder, name, columns, errors, handle_row, optional=()):
    """Run handle_row on every row; collect its errors with file and line."""
    for line, row in _rows(folder, name, columns, errors):
        try:
            blank = [c for c in columns if not row[c] and c not in optional]
            if blank:
                raise ValueError(f"empty value for {', '.join(blank)}")
            handle_row(line, row)
        except (ValueError, InvalidOperation) as exc:
            errors.append(f"{name}:{line}: {exc}")


def _add(table: dict, key, value):
    if key in table:
        raise ValueError(f"duplicate id {key}")
    table[key] = value


def _known(table: dict, key: str, what: str) -> str:
    if key not in table:
        raise ValueError(f"unknown {what} {key}")
    return key


def load(folder) -> Data:
    """Read every input file. Raise LoadError listing all bad rows."""
    folder, data, errors = Path(folder), Data(), []

    def course(_, r):
        tuition = money(Decimal(r["tuition"]))
        if tuition <= 0:
            raise ValueError("tuition must be positive")
        _add(data.courses, r["code"], Course(r["code"], r["name"], tuition))

    def centre(_, r):
        _add(data.centres, r["id"], Centre(r["id"], r["name"]))

    def batch(_, r):
        capacity = int(r["capacity"])
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        if r["is_star"] not in ("Y", "N"):
            raise ValueError("is_star must be Y or N")
        _add(data.batches, r["id"], Batch(
            r["id"], _known(data.courses, r["course"], "course"),
            _known(data.centres, r["centre"], "centre"), r["medium"], r["timing"],
            date.fromisoformat(r["start_date"]), capacity, r["is_star"] == "Y"))

    def student(_, r):
        _add(data.students, r["id"], Student(
            r["id"], r["name"], r["sibling_of"] or None, r["referrer_id"] or None))

    def key(_, r):
        questions = data.answer_key.setdefault(r["test_id"], [])
        if int(r["question"]) != len(questions) + 1:
            raise ValueError("questions must be numbered 1, 2, 3 ... in order")
        questions.append((r["section"], r["answer"].upper()))

    attempts_by_student: dict = {}

    def response(_, r):
        test_id = _known(data.answer_key, r["test_id"], "test")
        sid = _known(data.students, r["student_id"], "student")
        answers = tuple(a.strip().upper() for a in r["answers"].split("|"))
        expected = len(data.answer_key[test_id])
        if len(answers) != expected:
            raise ValueError(f"expected {expected} answers, got {len(answers)}")
        taken = attempts_by_student.setdefault(sid, set())
        if test_id in taken:
            raise ValueError(f"student {sid} already has a response for {test_id}")
        if len(taken) == 2:
            raise ValueError("only one re-test is allowed (BR-02)")
        taken.add(test_id)
        data.attempts.append(TestAttempt(
            test_id, sid, date.fromisoformat(r["result_date"]), answers))

    enrolment_ids: dict = {}

    def enrolment(_, r):
        plan = int(r["plan"])
        if plan not in PLANS:
            raise ValueError("plan must be 1, 2 or 4")
        _add(enrolment_ids, r["id"], True)
        data.enrolments.append(Enrolment(
            r["id"], _known(data.students, r["student_id"], "student"),
            _known(data.courses, r["course"], "course"),
            _known(data.centres, r["centre"], "centre"), r["medium"], r["timing"],
            date.fromisoformat(r["enrol_date"]), plan))

    def event(line, r):
        kind = r["event"].upper()
        if kind not in EVENT_ARGS:
            raise ValueError(f"unknown event {kind}")
        args = tuple(r["args"].split("|")) if r["args"] else ()
        if len(args) != EVENT_ARGS[kind]:
            raise ValueError(f"{kind} needs {EVENT_ARGS[kind]} argument(s)")
        data.events.append(Event(
            date.fromisoformat(r["date"]), kind,
            _known(enrolment_ids, r["enrolment_id"], "enrolment"), args, line))

    _each(folder, "courses.csv", ("code", "name", "tuition"), errors, course)
    _each(folder, "centres.csv", ("id", "name"), errors, centre)
    _each(folder, "batches.csv", ("id", "course", "centre", "medium", "timing",
          "start_date", "capacity", "is_star"), errors, batch)
    _each(folder, "students.csv", ("id", "name", "sibling_of", "referrer_id"), errors,
          student, optional=("sibling_of", "referrer_id"))
    _each(folder, "answer_key.csv", ("test_id", "question", "section", "answer"), errors, key)
    _each(folder, "responses.csv", ("test_id", "student_id", "result_date", "answers"),
          errors, response, optional=("answers",))
    _each(folder, "enrolments.csv", ("id", "student_id", "course", "centre", "medium",
          "timing", "enrol_date", "plan"), errors, enrolment)
    _each(folder, "events.csv", ("date", "event", "enrolment_id", "args"), errors, event)

    for s in data.students.values():
        for ref in (s.sibling_of, s.referrer_id):
            if ref and ref not in data.students:
                errors.append(f"students.csv: student {s.id} refers to unknown student {ref}")
    if errors:
        raise LoadError(errors)
    return data
