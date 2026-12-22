"""Usage: python -m engine <input folder>"""
import sys

from .commands import run
from .loader import LoadError, load


def main(argv) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        data = load(argv[0])
    except LoadError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(run(data), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
