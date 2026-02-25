#!/usr/bin/env python3
"""Convert Label Studio JSON export to DocBench annotation format.

Usage:
    python scripts/convert_labelstudio.py path/to/label_studio_export.json

Reads a Label Studio JSON export (rectangle labels + text transcriptions)
and writes individual annotation files into data/annotations/.

Handles Label Studio's filename prefixing (e.g., 'bacfa337-fiscal_page_001.png'
→ matched to 'fiscal_page_001.png' in data/raw/).
"""

import json
import logging
import re
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
ANNOTATIONS_DIR = PROJECT_ROOT / "data" / "annotations"

# Label Studio prefixes uploads with 8-char hex + dash
LS_PREFIX_RE = re.compile(r"^[0-9a-f]{8}-(.+)$")

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".webp"}


def _clean_markdown(text: str) -> str:
    """Strip markdown formatting from PaddleOCR prediction text."""
    if not text:
        return text
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"\*{1,3}(.+?)\*{1,3}", r"\1", text)
    return text.strip()


def strip_ls_prefix(filename: str) -> str:
    """Remove Label Studio's upload prefix from a filename.

    'bacfa337-fiscal_page_001.png' → 'fiscal_page_001.png'
    """
    m = LS_PREFIX_RE.match(filename)
    return m.group(1) if m else filename


def normalize(name: str) -> str:
    """Normalize a filename for fuzzy matching (lowercase, collapse whitespace/underscores)."""
    return re.sub(r"[\s_-]+", "", name.lower())


def match_to_raw(ls_filename: str):
    """Find the matching file in data/raw/ for a Label Studio filename."""
    clean = strip_ls_prefix(ls_filename)

    # Direct match
    if (RAW_DIR / clean).exists():
        return clean

    # Normalized match (handles space↔underscore, case differences)
    clean_norm = normalize(clean)
    for f in RAW_DIR.iterdir():
        if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS:
            if normalize(f.name) == clean_norm:
                return f.name

    return None


def rect_to_poly(
    x: float, y: float, width: float, height: float,
    img_w: int, img_h: int,
) -> list[float]:
    """Convert Label Studio percentage rectangle to absolute pixel polygon.

    Label Studio stores coordinates as percentages (0-100).
    Returns [x1,y1, x2,y2, x3,y3, x4,y4] in absolute pixels.
    """
    x1 = x / 100 * img_w
    y1 = y / 100 * img_h
    x2 = (x + width) / 100 * img_w
    y2 = (y + height) / 100 * img_h
    return [
        round(x1, 2), round(y1, 2),
        round(x2, 2), round(y1, 2),
        round(x2, 2), round(y2, 2),
        round(x1, 2), round(y2, 2),
    ]


def convert_task(task: dict):
    """Convert a single Label Studio task to DocBench annotation format."""
    image_url = task.get("data", {}).get("image", "")
    ls_filename = Path(image_url).name if image_url else ""
    if not ls_filename:
        return None

    # Match to actual file in data/raw/
    raw_filename = match_to_raw(ls_filename)
    if not raw_filename:
        log.warning("No match in data/raw/ for: %s", ls_filename)
        return None

    annotations = task.get("annotations", [])
    if not annotations:
        return None

    # Use the most recent annotation
    results = annotations[-1].get("result", [])

    # Extract image dimensions
    img_w = img_h = 0
    for r in results:
        if "original_width" in r:
            img_w = r["original_width"]
            img_h = r["original_height"]
            break

    # Build a map of region_id -> text from textarea results
    text_map: dict[str, str] = {}
    for r in results:
        if r.get("type") == "textarea":
            region_id = r.get("id", "")
            text_values = r.get("value", {}).get("text", [])
            if region_id and text_values:
                text_map[region_id] = text_values[0]

    # Convert rectangle labels to layout_dets
    layout_dets = []
    order = 0
    text_missing = 0
    for r in results:
        if r.get("type") != "rectanglelabels":
            continue

        order += 1
        value = r["value"]
        labels = value.get("rectanglelabels", [])
        if not labels:
            continue

        category = labels[0]
        poly = rect_to_poly(
            value["x"], value["y"],
            value["width"], value["height"],
            img_w, img_h,
        )

        det: dict = {
            "anno_id": order,
            "category_type": category,
            "poly": poly,
            "order": order,
            "ignore": False,
        }

        # Attach text from (in priority order):
        # 1. textarea result matched by region id
        # 2. meta.text[] (Label Studio meta box)
        region_id = r.get("id", "")
        meta_text = r.get("meta", {}).get("text", [])

        if region_id in text_map:
            det["text"] = _clean_markdown(text_map[region_id])
        elif meta_text and meta_text[0]:
            det["text"] = _clean_markdown(meta_text[0])
        else:
            det["text"] = ""
            text_missing += 1

        layout_dets.append(det)

    if text_missing:
        log.warning("  %s: %d/%d regions have no text transcription",
                     raw_filename, text_missing, len(layout_dets))

    # Preserve existing page_info from skeleton if available
    existing_anno_path = ANNOTATIONS_DIR / f"{Path(raw_filename).stem}.json"
    page_info = {
        "image_path": raw_filename,
        "source_file": "",
        "page_no": 1,
        "width": img_w,
        "height": img_h,
        "attributes": {
            "data_source": "",
            "language": "",
            "layout": "",
            "special_issues": [],
        },
    }
    if existing_anno_path.exists():
        try:
            with open(existing_anno_path) as f:
                existing = json.load(f)
            existing_pi = existing.get("page_info", {})
            page_info["source_file"] = existing_pi.get("source_file", "")
            page_info["page_no"] = existing_pi.get("page_no", 1)
            if existing_pi.get("attributes"):
                page_info["attributes"] = existing_pi["attributes"]
        except (json.JSONDecodeError, KeyError):
            pass

    return {
        "doc_id": Path(raw_filename).stem,
        "page_info": page_info,
        "layout_dets": layout_dets,
        "relations": [],
    }


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python scripts/convert_labelstudio.py <export.json>")
        sys.exit(1)

    export_path = Path(sys.argv[1])
    if not export_path.exists():
        log.error("File not found: %s", export_path)
        sys.exit(1)

    with open(export_path) as f:
        tasks = json.load(f)

    ANNOTATIONS_DIR.mkdir(parents=True, exist_ok=True)
    count = 0
    total_blocks = 0

    for task in tasks:
        anno = convert_task(task)
        if anno:
            out_path = ANNOTATIONS_DIR / f"{anno['doc_id']}.json"
            with open(out_path, "w") as f:
                json.dump(anno, f, indent=2, ensure_ascii=False)
            blocks = len(anno["layout_dets"])
            total_blocks += blocks
            log.info("  %s → %d blocks", anno["doc_id"], blocks)
            count += 1

    log.info("Converted %d documents (%d total blocks) → %s",
             count, total_blocks, ANNOTATIONS_DIR)


if __name__ == "__main__":
    main()
