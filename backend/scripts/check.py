"""Every backend check of CI in one command: app import, migrations, production start, imports, versions.

usage, from backend/: uv run python scripts/check.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
SECRETS = (
    "CONFAB_GITHUB_CLIENT_ID",
    "CONFAB_GITHUB_CLIENT_SECRET",
    "CONFAB_ALLOWED_GITHUB_IDS",
    "CONFAB_FRONTEND_URL",
    "CONFAB_JWT_SECRET_KEY",
)


def python(*args: str, **env: str) -> subprocess.CompletedProcess[str]:
    """Run Python in backend/ without this shell's CONFAB_ and VERCEL settings."""
    clean = {
        k: v for k, v in os.environ.items() if not k.startswith(("CONFAB_", "VERCEL"))
    }
    return subprocess.run(
        [sys.executable, *args],
        cwd=BACKEND,
        env={**clean, "PYTHONPATH": str(BACKEND / "src"), **env},
        capture_output=True,
        text=True,
    )


def app_and_migrations() -> list[str]:
    """The app imports, and the migrations build the schema of the models from an empty database.

    A throwaway SQLite file keeps both away from any real database.
    """
    problems = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        url = f"sqlite:///{(Path(folder) / 'check.db').as_posix()}"
        for args in (
            ("-c", "from confab.main import app; assert app.routes"),
            ("-m", "alembic", "upgrade", "head"),
            ("-m", "alembic", "check"),
        ):
            done = python(*args, CONFAB_DATABASE_URL=url)
            if done.returncode:
                problems.append(f"python {' '.join(args)}\n{done.stdout}{done.stderr}")
    return problems


def production_needs_its_secrets() -> list[str]:
    """A Vercel deploy with a missing variable has to fail at the start instead of running open.

    The database address is given, so only the missing secrets can be the reason to refuse.
    """
    done = python(
        "-c",
        "import confab.main",
        CONFAB_ENVIRONMENT="production",
        CONFAB_DATABASE_URL="sqlite://",
    )
    if done.returncode == 0:
        return ["confab.main imported in production mode with no secrets set."]
    refusal = done.stderr.strip().rpartition("\n")[2]  # above it is the traceback
    absent = [name for name in SECRETS if name not in refusal]
    return [f"no refusal over {', '.join(absent)}:\n{done.stderr}"] if absent else []


def imports_are_relative() -> list[str]:
    """Vercel loads the app as src.confab.main, so an absolute import passes here and breaks there."""
    package = BACKEND / "src" / "confab"
    return [
        f"{path.relative_to(ROOT).as_posix()}:{number}: {line.strip()}"
        for path in sorted(package.rglob("*.py"))
        if "migrations" not in path.parts
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if re.match(r"\s*(from|import) confab", line)
    ]


def versions_agree() -> list[str]:
    """deploy-frontend.yml waits for the live API to report the page's version, so a missed bump fails here."""
    init = (BACKEND / "src/confab/__init__.py").read_text(encoding="utf-8")
    found = re.search(r'^__version__\s*=\s*"([^"]+)"', init, re.M)
    places = {
        "package.json": json.loads((ROOT / "package.json").read_text(encoding="utf-8"))[
            "version"
        ],
        "frontend/package.json": json.loads(
            (ROOT / "frontend/package.json").read_text(encoding="utf-8")
        )["version"],
        "backend/pyproject.toml": tomllib.loads(
            (BACKEND / "pyproject.toml").read_text(encoding="utf-8")
        )["project"]["version"],
        "backend/src/confab/__init__.py": found.group(1) if found else "missing",
    }
    expected = places["package.json"]
    return [
        f"{name} is {version} but package.json is {expected}"
        for name, version in places.items()
        if version != expected
    ]


def main() -> int:
    failed = False
    for check in (
        app_and_migrations,
        production_needs_its_secrets,
        imports_are_relative,
        versions_agree,
    ):
        problems = check()
        failed = failed or bool(problems)
        print("FAIL" if problems else "ok  ", check.__name__.replace("_", " "))
        for problem in problems:
            print(problem)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
