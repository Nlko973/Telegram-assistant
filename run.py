from __future__ import annotations

import asyncio
from importlib import metadata
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
REQUIREMENTS = ROOT / "requirements.txt"


def _required_packages() -> list[tuple[str, str | None]]:
    packages: list[tuple[str, str | None]] = []
    for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        value = line.strip()
        if not value or value.startswith("#"):
            continue
        if "==" in value:
            name, version = value.split("==", 1)
            packages.append((name.strip(), version.strip()))
        else:
            packages.append((value, None))
    return packages


def _dependencies_ready() -> bool:
    for package, expected_version in _required_packages():
        try:
            installed_version = metadata.version(package)
        except metadata.PackageNotFoundError:
            return False
        if expected_version and installed_version != expected_version:
            return False
    return True


def _install_dependencies() -> None:
    if _dependencies_ready():
        return
    subprocess.check_call(
        [sys.executable, "-m", "pip", "install", "-r", str(REQUIREMENTS)],
        cwd=ROOT,
    )


def main() -> None:
    _install_dependencies()
    from app.main import main as app_main

    asyncio.run(app_main())


if __name__ == "__main__":
    main()
