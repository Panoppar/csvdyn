"""Shared safety guard for every mock-data script in this directory.

Call require_dev_environment() as the first thing a script does (before
generating or uploading anything). It reads data_platform/.env's own
ENVIRONMENT setting -- not an OS environment variable -- so the check
reflects whatever machine's docker-compose stack this script would
actually be talking to, regardless of what shell it's run from.

This can't be a confirm-and-continue prompt: a mock-data script run
unattended (e.g. from a scheduled task or a remote session) must fail
closed, not wait on a prompt nobody will see. There is deliberately no
override flag -- the one way to run mock-data scripts against a stack
is for that stack's own data_platform/.env to say ENVIRONMENT=development
(or to omit ENVIRONMENT entirely, which this treats the same way, to
avoid breaking existing dev setups predating this guard). Setting
ENVIRONMENT=production is meant to be a one-way door.
"""
import pathlib
import sys

ENV_FILE = pathlib.Path(__file__).resolve().parent.parent / "data_platform" / ".env"


def _read_environment_setting() -> str:
    if not ENV_FILE.exists():
        return "development"
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("ENVIRONMENT=") or line.startswith("ENVIRONMENT ="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return "development"


def require_dev_environment(script_name: str) -> None:
    setting = _read_environment_setting()
    if setting.lower() == "production":
        print(
            f"REFUSING TO RUN: {script_name}\n"
            f"\n"
            f"{ENV_FILE} has ENVIRONMENT=production.\n"
            f"This script generates or uploads fictional/synthetic hospital data --\n"
            f"it must never run against a production deployment. If this really is\n"
            f"a development machine, fix its ENVIRONMENT setting in that file.\n",
            file=sys.stderr,
        )
        raise SystemExit(1)
