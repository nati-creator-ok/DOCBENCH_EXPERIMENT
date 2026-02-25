#!/usr/bin/env python3
"""Generate a dataset manifest JSON listing all registered documents.

Usage:
    python scripts/generate_manifest.py
    python scripts/generate_manifest.py --output data/manifest.json
"""

import argparse
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
ANNOTATIONS_DIR = PROJECT_ROOT / "data" / "annotations"

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".webp"}


def build_manifest() -> dict:
    """Scan data directories and build a manifest."""
    raw_files = sorted(
        f for f in RAW_DIR.iterdir()
        if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS
    ) if RAW_DIR.exists() else []

    documents = []
    annotated_count = 0

    for raw_file in raw_files:
        anno_path = ANNOTATIONS_DIR / f"{raw_file.stem}.json"
        has_annotation = anno_path.exists()
        block_count = 0
        source_file = ""
        language = ""

        if has_annotation:
            with open(anno_path) as f:
                anno = json.load(f)
            block_count = len(anno.get("layout_dets", []))
            source_file = anno.get("page_info", {}).get("source_file", "")
            language = anno.get("page_info", {}).get("attributes", {}).get("language", "")

        is_annotated = has_annotation and block_count > 0
        if is_annotated:
            annotated_count += 1

        documents.append({
            "image": raw_file.name,
            "source_file": source_file,
            "language": language,
            "annotation_file": anno_path.name if has_annotation else None,
            "annotated": is_annotated,
            "block_count": block_count,
        })

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_documents": len(documents),
        "annotated": annotated_count,
        "unannotated": len(documents) - annotated_count,
        "documents": documents,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate dataset manifest")
    parser.add_argument("--output", type=Path,
                        default=PROJECT_ROOT / "data" / "manifest.json",
                        help="Output path for manifest JSON")
    args = parser.parse_args()

    manifest = build_manifest()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    log.info("Manifest: %s", args.output)
    log.info("  Total: %d | Annotated: %d | Unannotated: %d",
             manifest["total_documents"], manifest["annotated"], manifest["unannotated"])


if __name__ == "__main__":
    main()
