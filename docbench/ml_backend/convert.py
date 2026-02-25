"""Convert PaddleOCR ParseResponse to Label Studio prediction format."""

import logging
import re
import uuid

from config import LABEL_MAP, DEFAULT_LABEL, LS_RECT_NAME, LS_TEXT_NAME, LS_IMAGE_NAME

log = logging.getLogger(__name__)


def _bbox_to_ls(bbox: dict, page_w: float, page_h: float) -> dict:
    """Convert PaddleOCR pixel bbox {l,t,r,b} to LS percentage coords."""
    x = bbox["l"] / page_w * 100.0
    y = bbox["t"] / page_h * 100.0
    w = (bbox["r"] - bbox["l"]) / page_w * 100.0
    h = (bbox["b"] - bbox["t"]) / page_h * 100.0
    return {
        "x": round(max(0, min(x, 100)), 4),
        "y": round(max(0, min(y, 100)), 4),
        "width": round(max(0, min(w, 100 - max(0, x))), 4),
        "height": round(max(0, min(h, 100 - max(0, y))), 4),
        "rotation": 0,
    }


def _map_label(paddle_label: str) -> str:
    """Map PaddleOCR block_label to DocBench category_type."""
    label = LABEL_MAP.get(paddle_label)
    if label:
        return label
    # Try lowercase / normalized
    label = LABEL_MAP.get(paddle_label.lower().strip())
    if label:
        return label
    log.warning("Unknown PaddleOCR label %r, falling back to %r", paddle_label, DEFAULT_LABEL)
    return DEFAULT_LABEL


def convert_parse_response(
    data: dict,
    img_width: int,
    img_height: int,
) -> list[dict]:
    """Convert PaddleOCR ParseResponse dict to Label Studio result[] array.

    Args:
        data: The full ParseResponse JSON from PaddleOCR.
        img_width: Original image width in pixels.
        img_height: Original image height in pixels.

    Returns:
        List of Label Studio result dicts (rectanglelabels + textarea pairs).
    """
    results = data.get("results", [])
    pages = data.get("pages", {})

    # Determine page dimensions (prefer PaddleOCR's reported size)
    page_w, page_h = float(img_width), float(img_height)
    page_info = pages.get("1", {})
    if page_info and page_info.get("size"):
        page_w = float(page_info["size"].get("width", page_w))
        page_h = float(page_info["size"].get("height", page_h))

    ls_results = []

    for item in results:
        prov_list = item.get("prov", [])
        if not prov_list:
            continue

        bbox_data = prov_list[0].get("bbox", {})
        if not bbox_data or bbox_data.get("r", 0) == 0:
            continue

        region_id = str(uuid.uuid4())[:10]
        mapped_label = _map_label(item.get("type", "text"))
        raw_text = (item.get("markdown") or "").strip()
        # Strip markdown heading prefixes (### Title → Title) and bold/italic
        text_content = re.sub(r"^#{1,6}\s+", "", raw_text, flags=re.MULTILINE)
        text_content = re.sub(r"\*{1,3}(.+?)\*{1,3}", r"\1", text_content).strip()
        ls_bbox = _bbox_to_ls(bbox_data, page_w, page_h)

        # Rectangle label entry
        ls_results.append({
            "id": region_id,
            "type": "rectanglelabels",
            "from_name": LS_RECT_NAME,
            "to_name": LS_IMAGE_NAME,
            "original_width": img_width,
            "original_height": img_height,
            "value": {
                **ls_bbox,
                "rectanglelabels": [mapped_label],
            },
        })

        # Textarea entry (linked by same id)
        if text_content:
            ls_results.append({
                "id": region_id,
                "type": "textarea",
                "from_name": LS_TEXT_NAME,
                "to_name": LS_IMAGE_NAME,
                "original_width": img_width,
                "original_height": img_height,
                "value": {
                    **ls_bbox,
                    "text": [text_content],
                },
            })

    log.info("Converted %d PaddleOCR elements → %d LS results", len(results), len(ls_results))
    return ls_results
