"""Docker container inspection and Label Studio database helpers."""

import json
import subprocess
from dataclasses import dataclass


@dataclass
class ContainerStatus:
    name: str
    running: bool
    status: str
    health: str


def get_container_status(container_name: str) -> ContainerStatus:
    """Check if a Docker container is running and its health state."""
    try:
        result = subprocess.run(
            [
                "docker", "inspect", "--format",
                '{"running": {{.State.Running}}, '
                '"status": "{{.State.Status}}", '
                '"health": "{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}"}',
                container_name,
            ],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode != 0:
            return ContainerStatus(container_name, False, "not found", "unknown")
        info = json.loads(result.stdout)
        return ContainerStatus(
            container_name, info["running"], info["status"], info["health"],
        )
    except Exception:
        return ContainerStatus(container_name, False, "error", "unknown")


def get_ls_task_stats(container: str, project_id: int) -> dict:
    """Query Label Studio SQLite for task and annotation counts."""
    script = (
        'import sqlite3, json\n'
        'conn = sqlite3.connect("/label-studio/data/label_studio.sqlite3")\n'
        'cur = conn.cursor()\n'
        'cur.execute("SELECT COUNT(*) FROM task WHERE project_id = ?", (%d,))\n'
        'total = cur.fetchone()[0]\n'
        'cur.execute("SELECT COUNT(DISTINCT t.id) FROM task t '
        'JOIN task_completion tc ON t.id = tc.task_id '
        'WHERE t.project_id = ?", (%d,))\n'
        'submitted = cur.fetchone()[0]\n'
        'conn.close()\n'
        'print(json.dumps({"total": total, "submitted": submitted, '
        '"pending": total - submitted}))\n'
    ) % (project_id, project_id)

    try:
        result = subprocess.run(
            ["docker", "exec", container, "python3", "-c", script],
            capture_output=True, text=True, timeout=15,
        )
        if result.returncode == 0:
            return json.loads(result.stdout)
        return {"total": 0, "submitted": 0, "pending": 0, "error": result.stderr.strip()}
    except Exception as e:
        return {"total": 0, "submitted": 0, "pending": 0, "error": str(e)}
