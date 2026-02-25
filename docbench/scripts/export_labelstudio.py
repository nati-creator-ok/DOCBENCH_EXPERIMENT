#!/usr/bin/env python3
"""Export annotations directly from the Label Studio database.

Reads submitted annotations from the LS SQLite database (mounted via Docker
volume) and writes a standard LS JSON export file that convert_labelstudio.py
can consume.

Usage:
    python scripts/export_labelstudio.py
    python scripts/export_labelstudio.py --output data/exports/ls_export.json
"""

import argparse
import json
import logging
import subprocess
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "exports" / "ls_export.json"


def export_from_docker(container: str = "docbench-label-studio-1") -> list[dict]:
    """Export annotations by running a query inside the LS container."""
    script = '''
import sqlite3, json

conn = sqlite3.connect("/label-studio/data/label_studio.sqlite3")
cur = conn.cursor()

# Get all tasks with their latest submitted annotation
cur.execute("""
    SELECT t.id, t.data, tc.result, tc.created_at
    FROM task t
    JOIN task_completion tc ON t.id = tc.task_id
    ORDER BY t.id
""")

tasks = []
for task_id, data_str, result_str, created_at in cur.fetchall():
    data = json.loads(data_str) if data_str else {}
    result = json.loads(result_str) if result_str else []
    tasks.append({
        "id": task_id,
        "data": data,
        "annotations": [{
            "id": task_id,
            "result": result,
            "created_at": created_at,
        }],
    })

conn.close()
print(json.dumps(tasks))
'''
    try:
        result = subprocess.run(
            ["docker", "exec", container, "python3", "-c", script],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode != 0:
            log.error("Docker exec failed: %s", result.stderr.strip())
            sys.exit(1)
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        log.error("Docker exec timed out")
        sys.exit(1)
    except json.JSONDecodeError:
        log.error("Invalid JSON from container: %s", result.stdout[:200])
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Export Label Studio annotations")
    parser.add_argument("--output", "-o", type=Path, default=DEFAULT_OUTPUT,
                        help="Output JSON file path")
    parser.add_argument("--container", default="docbench-label-studio-1",
                        help="Label Studio container name")
    args = parser.parse_args()

    log.info("Exporting annotations from Label Studio...")
    tasks = export_from_docker(args.container)

    if not tasks:
        log.warning("No submitted annotations found")
        sys.exit(0)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w") as f:
        json.dump(tasks, f, indent=2, ensure_ascii=False)

    log.info("Exported %d annotated tasks → %s", len(tasks), args.output)
    return args.output


if __name__ == "__main__":
    main()
