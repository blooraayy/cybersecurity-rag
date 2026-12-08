from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    command = [sys.executable, str(ROOT / "scripts" / "validate_lab10.py")]
    completed = subprocess.run(command, cwd=ROOT, check=False)
    if completed.returncode:
        raise SystemExit("Lab 10 validation failed. Review reports/lab10_composition.json.")

    files = [
        ROOT / "data/golden_set/questions.csv",
        ROOT / "data/golden_set/unanswerable.csv",
        ROOT / "data/golden_set/judgments.csv",
        ROOT / "data/golden_set/relevance_criterion.txt",
        ROOT / "data/golden_set/pool_to_judge.csv",
        ROOT / "data/golden_set/pool_runs.csv",
        ROOT / "reports/lab10_composition.json",
        ROOT / "reports/lab10_pool_plans.json",
        ROOT / "reports/lab10_unanswerable_checks.json",
        ROOT / "scripts/pool.py",
        ROOT / "scripts/validate_lab10.py",
        ROOT / "scripts/check_unanswerable.py",
        ROOT / "scripts/export_lab10.py",
    ]
    missing = [str(path) for path in files if not path.is_file()]
    if missing:
        raise FileNotFoundError("Cannot create the complete Lab 10 ZIP. Missing: " + ", ".join(missing))

    summary = json.loads((ROOT / "reports/lab10_composition.json").read_text(encoding="utf-8"))
    if summary["warnings"]:
        raise RuntimeError("Resolve the Lab 10 warnings before exporting the final ZIP.")

    archive_path = ROOT / "output" / "lab10.zip"
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive_path, "w", ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(ROOT).as_posix())
        archive.write(ROOT / "data/golden_set/pool_to_judge.csv", "data/golden_set/pool_to_judge.csv")
        archive.write(ROOT / "data/golden_set/pool_runs.csv", "data/golden_set/pool_runs.csv")
    print(archive_path)


if __name__ == "__main__":
    main()
