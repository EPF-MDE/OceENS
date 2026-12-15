import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent


def check(project, files):
    (project / "tach.toml").write_text((ROOT / "tach.toml").read_text())
    for name, source in {"__init__.py": "", **files}.items():
        path = project / "src" / "app" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source)
    return subprocess.run(
        [sys.executable, ROOT / "scripts" / "check_cycles.py"],
        cwd=project, capture_output=True, text=True, timeout=60,
    )


@pytest.mark.parametrize("files, cycle", [
    (
        {
            "accounts/__init__.py": "import app.surveys", "surveys/__init__.py": "import app.accounts",
        },
        "app.accounts <-> app.surveys",
    ),
    (
        {"accounts/__init__.py": "from app.loader import load", "loader.py": "import app.accounts"},
        "app.accounts <-> app.loader",
    ),
    (
        {
            "accounts/__init__.py": "import app.loader", "loader.py": "import app.surveys",
            "surveys/__init__.py": "import app.accounts",
        },
        "app.accounts <-> app.loader <-> app.surveys",
    ),
])
def test_a_cycle_is_refused_even_through_a_module_outside_every_package(tmp_path, files, cycle):
    result = check(tmp_path, files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert cycle in result.stdout


def test_a_loose_module_that_only_uses_packages_is_accepted(tmp_path):
    result = check(tmp_path, {
        "main.py": "import app.accounts\nimport app.loader", "loader.py": "import app.accounts",
        "accounts/__init__.py": "",
    })
    assert result.returncode == 0, result.stdout + result.stderr
