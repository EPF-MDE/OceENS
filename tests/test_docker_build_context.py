from fnmatch import fnmatch
from pathlib import Path

import pytest

from oceens.core.seed import SEEDED_SURVEYS
from oceens.seed_data import DATA_DIR

PROJECT_ROOT = Path(__file__).resolve().parent.parent

SEED_FILES = [DATA_DIR / "Program_list.csv"] + [
    DATA_DIR / survey["answers_file"] for survey in SEEDED_SURVEYS
]


def dockerignore_patterns():
    lines = (PROJECT_ROOT / ".dockerignore").read_text().splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def is_excluded(path, patterns):
    parts = path.split("/")
    candidates = ["/".join(parts[: i + 1]) for i in range(len(parts))]
    excluded = False
    for pattern in patterns:
        negated = pattern.startswith("!")
        pattern = pattern.removeprefix("!").strip("/")
        if any(fnmatch(candidate, pattern) for candidate in candidates):
            excluded = not negated
    return excluded


@pytest.mark.parametrize("seed_file", SEED_FILES, ids=lambda path: path.name)
def test_seed_file_is_in_build_context(seed_file):
    assert seed_file.exists()
    relative_path = seed_file.relative_to(PROJECT_ROOT).as_posix()
    assert not is_excluded(relative_path, dockerignore_patterns())
