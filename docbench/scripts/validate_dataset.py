#!/usr/bin/env python3
"""Validate dataset integrity: annotations, images, and schema conformance.

Usage:
    python scripts/validate_dataset.py
    python scripts/validate_dataset.py --strict

Checks:
  - Every image in data/raw/ has a matching annotation JSON
  - Every annotation JSON references an existing image
  - Annotation files conform to the JSON schema
  - No duplicate doc_ids or anno_ids
  - Reading order is sequential
"""

import argparse
import json
import logging
import sys
from pathlib import Path

try:
    import jsonschema
    HAS_JSONSCHEMA = True
except (ImportError, Exception):
    HAS_JSONSCHEMA = False

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
ANNOTATIONS_DIR = PROJECT_ROOT / "data" / "annotations"
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "ground_truth_schema.json"

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".webp"}


def load_schema() -> dict:
    """Load the layout_det sub-schema for per-file validation."""
    with open(SCHEMA_PATH) as f:
        full_schema = json.load(f)
    return full_schema


class ValidationResult:
    def __init__(self):
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, msg: str) -> None:
        self.errors.append(msg)
        log.error(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)
        log.warning(msg)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0


def validate_annotation_schema(anno: dict, schema: dict, filename: str,
                                result: ValidationResult) -> None:
    """Validate a single annotation dict against the document sub-schema."""
    if not HAS_JSONSCHEMA:
        return

    doc_schema = schema.get("$defs", {}).get("page", schema.get("$defs", {}).get("document", {}))
    if not doc_schema:
        return

    # Build a resolvable schema with definitions
    check_schema = {
        **doc_schema,
        "$defs": schema.get("$defs", {}),
    }
    try:
        jsonschema.validate(anno, check_schema)
    except jsonschema.ValidationError as e:
        result.error(f"{filename}: Schema violation at {e.json_path}: {e.message}")


def validate_annotation_logic(anno: dict, filename: str,
                               result: ValidationResult) -> None:
    """Business-logic checks beyond JSON schema."""
    page_info = anno.get("page_info", {})

    # Image exists?
    image_path = page_info.get("image_path", "")
    if image_path:
        full_path = RAW_DIR / image_path
        if not full_path.exists():
            result.error(f"{filename}: Image not found: {image_path}")
    else:
        result.error(f"{filename}: Missing page_info.image_path")

    # Dimensions?
    if not page_info.get("width") or not page_info.get("height"):
        result.warn(f"{filename}: Missing page dimensions")

    # layout_dets checks
    layout_dets = anno.get("layout_dets", [])
    anno_ids = set()
    orders = []

    for i, det in enumerate(layout_dets):
        aid = det.get("anno_id")
        if aid is not None:
            if aid in anno_ids:
                result.error(f"{filename}: Duplicate anno_id {aid}")
            anno_ids.add(aid)

        order = det.get("order")
        if order is not None:
            orders.append(order)

        poly = det.get("poly", [])
        if poly and len(poly) != 8:
            result.error(f"{filename}: layout_dets[{i}] poly has {len(poly)} values, expected 8")

        # Text content for text-bearing blocks
        cat = det.get("category_type", "")
        text_types = {"title", "text_block", "table_caption", "figure_caption",
                      "equation_isolated", "code_txt", "reference", "list_item"}
        if cat in text_types and not det.get("text") and not det.get("ignore"):
            result.warn(f"{filename}: layout_dets[{i}] ({cat}) has no text")

    # Sequential reading order
    if orders:
        expected = list(range(1, len(orders) + 1))
        if sorted(orders) != expected:
            result.warn(f"{filename}: Reading order not sequential 1..{len(orders)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate dataset integrity")
    parser.add_argument("--strict", action="store_true",
                        help="Treat warnings as errors")
    args = parser.parse_args()

    result = ValidationResult()

    for d in (RAW_DIR, ANNOTATIONS_DIR):
        if not d.exists():
            result.error(f"Directory not found: {d}")
    if not result.ok:
        sys.exit(1)

    # Load schema
    schema = {}
    if SCHEMA_PATH.exists():
        schema = load_schema()
    else:
        result.warn(f"Schema not found at {SCHEMA_PATH}, skipping schema validation")

    # Index files
    raw_files = {
        f.stem: f for f in RAW_DIR.iterdir()
        if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS
    }
    anno_files = {
        f.stem: f for f in ANNOTATIONS_DIR.iterdir()
        if f.is_file() and f.suffix == ".json"
    }

    # Cross-check
    for stem in sorted(raw_files):
        if stem not in anno_files:
            result.warn(f"Image '{raw_files[stem].name}' has no annotation")

    for stem in sorted(anno_files):
        if stem not in raw_files:
            result.warn(f"Annotation '{anno_files[stem].name}' has no matching image")

    # Validate each annotation
    doc_ids: set[str] = set()
    for stem in sorted(anno_files):
        anno_path = anno_files[stem]
        try:
            with open(anno_path) as f:
                anno = json.load(f)
        except json.JSONDecodeError as e:
            result.error(f"{anno_path.name}: Invalid JSON — {e}")
            continue

        # Schema validation
        if schema:
            validate_annotation_schema(anno, schema, anno_path.name, result)

        # Logic validation
        validate_annotation_logic(anno, anno_path.name, result)

        # Unique doc_ids
        doc_id = anno.get("doc_id", "")
        if doc_id:
            if doc_id in doc_ids:
                result.error(f"Duplicate doc_id '{doc_id}' in {anno_path.name}")
            doc_ids.add(doc_id)

    # Summary
    total = len(raw_files)
    annotated = sum(
        1 for s in raw_files if s in anno_files
    )
    print(f"\nDataset: {total} images, {annotated} with annotations")
    print(f"Errors: {len(result.errors)}, Warnings: {len(result.warnings)}")

    if args.strict and result.warnings:
        log.error("STRICT mode: %d warnings treated as errors", len(result.warnings))
        sys.exit(1)

    if not result.ok:
        sys.exit(1)

    print("VALIDATION PASSED")


if __name__ == "__main__":
    main()
