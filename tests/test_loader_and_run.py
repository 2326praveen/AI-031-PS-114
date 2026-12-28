import shutil
from pathlib import Path

import pytest

from engine.commands import run
from engine.loader import LoadError, load
from engine.models import Enrolment, Status, TransitionError

SAMPLE = Path(__file__).parent.parent / "sample_data"


def test_sample_data_runs_and_lists_pending_modules():
    text = run(load(SAMPLE))
    assert "T1 S1 PHY=8 MAT=8 total=16 percentile=100.00 cutoff=PASS waiver=90%" in text
    assert "E1 S1 2026-05-16 waiver=90%" in text
    assert "E2 S2 2026-05-17 waiver=0%" in text
    assert "== ALLOCATION LISTS ==" in text
    assert "== PENDING MODULES ==" not in text
    assert text == run(load(SAMPLE))  # deterministic


def test_bad_rows_are_reported_with_file_and_line(tmp_path):
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    with (tmp_path / "enrolments.csv").open("a") as handle:
        handle.write("E9,NOPE,JEE2,C1,EN,AM,2026-05-16,2\n")
        handle.write("E1,S1,JEE2,C1,EN,AM,2026-05-16,3\n")
    with pytest.raises(LoadError) as caught:
        load(tmp_path)
    assert "enrolments.csv:4: unknown student NOPE" in caught.value.errors
    assert "enrolments.csv:5: plan must be 1, 2 or 4" in caught.value.errors


def test_third_attempt_is_rejected(tmp_path):
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    with (tmp_path / "answer_key.csv").open("a") as handle:
        handle.write("T2,1,PHY,A\nT3,1,PHY,A\n")
    with (tmp_path / "responses.csv").open("a") as handle:
        handle.write("T2,S1,2026-05-02,A\nT3,S1,2026-05-03,A\n")
    with pytest.raises(LoadError, match="only one re-test"):
        load(tmp_path)


def test_disallowed_state_change_is_rejected():
    e = Enrolment("E", "S", "C", "CE", "EN", "AM", None, 1)
    with pytest.raises(TransitionError):
        e.move_to(Status.REFUNDED)
