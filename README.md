# AI-031 · PS-114: Batch Allocation, Scholarship Test and Refund Policy Engine

Python 3.10+, standard library only. Design: [AI-031-PS-114-design.md](AI-031-PS-114-design.md).

## Run

    python -m engine sample_data

## Test

    pip install pytest
    python -m pytest

## Status

| Module | Owner | Rules | State |
|---|---|---|---|
| Intake and scholarship | Darain | BR-01, 02, 12 | happy path and tests |
| Batches | Devananda | BR-03, 04, 09, 10 | implemented and tested |
| Money | Praveen | BR-05, 06, 07, 08, 11 | implemented and tested |

`sample_data/` is made up. The input column names are our assumption until the
mentor's files arrive; see `engine/loader.py`.
