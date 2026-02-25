#!/usr/bin/env python3
"""Import images from data/raw/ into Label Studio as tasks.

Copies each image into the LS upload directory, creates the file-upload
record and the task record in the LS SQLite database.  Only images that
are not yet present (by base filename) are imported.

Usage:
    python scripts/import_labelstudio.py
    python scripts/import_labelstudio.py --project 1 --container docbench-label-studio-1
"""

import argparse
import json
import logging
import os
import subprocess
import sys
import uuid
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".webp"}


def _ls_filename(name):
    """Replicate Label Studio's filename convention: spaces → underscores."""
    return name.replace(" ", "_")


def _hex_prefix():
    """Generate an 8-char hex prefix like Label Studio does."""
    return uuid.uuid4().hex[:8]


def get_existing_images(container, project_id):
    """Return set of LS-normalised filenames already present as tasks."""
    script = '''
import sqlite3, json
conn = sqlite3.connect("/label-studio/data/label_studio.sqlite3")
cur = conn.cursor()
cur.execute("SELECT data FROM task WHERE project_id = ?", ({project_id},))
names = set()
for (data_str,) in cur.fetchall():
    data = json.loads(data_str) if data_str else {{}}
    img = data.get("image", "")
    # extract base filename after prefix: /data/upload/1/<8hex>-<name>
    if "-" in img.split("/")[-1]:
        names.add(img.split("/")[-1].split("-", 1)[1])
conn.close()
print(json.dumps(list(names)))
'''.format(project_id=project_id)

    result = subprocess.run(
        ["docker", "exec", container, "python3", "-c", script],
        capture_output=True, text=True, timeout=15,
    )
    if result.returncode != 0:
        log.error("Failed to query existing tasks: %s", result.stderr.strip())
        sys.exit(1)
    return set(json.loads(result.stdout))


def import_images(container, project_id, images):
    """Copy images into LS and create DB records.

    Returns number of tasks created.
    """
    if not images:
        return 0

    # Build the import payload: list of (local_path, ls_filename, prefix)
    payload = []
    for img_path in images:
        ls_name = _ls_filename(img_path.name)
        prefix = _hex_prefix()
        payload.append({
            "local": str(img_path),
            "ls_name": ls_name,
            "prefix": prefix,
            "dest": "{}-{}".format(prefix, ls_name),
        })

    # 1) Copy files into the LS upload directory
    upload_dir = "/label-studio/data/media/upload/{}".format(project_id)
    for item in payload:
        # docker cp local_file container:dest
        dest_path = "{}:{}/{}".format(container, upload_dir, item["dest"])
        cp_result = subprocess.run(
            ["docker", "cp", item["local"], dest_path],
            capture_output=True, text=True,
        )
        if cp_result.returncode != 0:
            log.error("docker cp failed for %s: %s", item["local"], cp_result.stderr.strip())
            continue
        log.info("  Copied %s → %s", item["ls_name"], item["dest"])

    # 2) Insert DB records inside the container (pass data via stdin)
    records_json = json.dumps(payload)
    insert_script = r'''
import sqlite3, json, datetime, sys

input_data = json.loads(sys.stdin.read())
records = input_data["records"]
project_id = input_data["project_id"]

conn = sqlite3.connect("/label-studio/data/label_studio.sqlite3")
cur = conn.cursor()

now = datetime.datetime.utcnow().isoformat() + "Z"
created = 0

for rec in records:
    upload_path = "upload/%d/%s" % (project_id, rec["dest"])
    data_path = "/data/upload/%d/%s" % (project_id, rec["dest"])

    cur.execute(
        "INSERT INTO data_import_fileupload (file, project_id, user_id) VALUES (?, ?, ?)",
        (upload_path, project_id, 1),
    )
    upload_id = cur.lastrowid

    cur.execute(
        "SELECT COALESCE(MAX(inner_id), 0) + 1 FROM task WHERE project_id = ?",
        (project_id,),
    )
    inner_id = cur.fetchone()[0]

    data_json = json.dumps({"image": data_path})
    cur.execute(
        "INSERT INTO task"
        " (data, created_at, updated_at, is_labeled, project_id, meta,"
        "  overlap, file_upload_id, inner_id,"
        "  total_annotations, cancelled_annotations, total_predictions,"
        "  comment_count, unresolved_comment_count)"
        " VALUES (?, ?, ?, 0, ?, '{}', 1, ?, ?, 0, 0, 0, 0, 0)",
        (data_json, now, now, project_id, upload_id, inner_id),
    )
    created += 1

conn.commit()
conn.close()
print(created)
'''
    stdin_data = json.dumps({"records": payload, "project_id": project_id})

    result = subprocess.run(
        ["docker", "exec", "-i", container, "python3", "-c", insert_script],
        input=stdin_data, capture_output=True, text=True, timeout=30,
    )
    if result.returncode != 0:
        log.error("DB insert failed: %s", result.stderr.strip())
        sys.exit(1)

    return int(result.stdout.strip())


def main():
    parser = argparse.ArgumentParser(description="Import images into Label Studio")
    parser.add_argument("--project", type=int, default=1,
                        help="Label Studio project ID (default: 1)")
    parser.add_argument("--container", default="docbench-label-studio-1",
                        help="Label Studio container name")
    args = parser.parse_args()

    if not RAW_DIR.is_dir():
        log.error("Raw directory not found: %s", RAW_DIR)
        sys.exit(1)

    # Collect local images
    local_images = sorted(
        p for p in RAW_DIR.iterdir()
        if p.suffix.lower() in IMAGE_EXTENSIONS
    )
    if not local_images:
        log.warning("No images found in %s", RAW_DIR)
        sys.exit(0)

    log.info("Found %d image(s) in %s", len(local_images), RAW_DIR)

    # Find which are already in LS
    existing = get_existing_images(args.container, args.project)
    to_import = [
        img for img in local_images
        if _ls_filename(img.name) not in existing
    ]

    if not to_import:
        log.info("All images already imported — nothing to do")
        sys.exit(0)

    log.info("Importing %d new image(s)...", len(to_import))
    count = import_images(args.container, args.project, to_import)
    log.info("Created %d task(s) in Label Studio (project %d)", count, args.project)
    log.info("Restart Label Studio to pick up new tasks: docker compose restart label-studio")


if __name__ == "__main__":
    main()
