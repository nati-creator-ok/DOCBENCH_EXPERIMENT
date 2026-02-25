#!/usr/bin/env python3
"""Test PaddleOCR ML backend predictions locally.

Two modes:
  1. Direct PaddleOCR (default): sends image to PaddleOCR, converts locally.
  2. Via ML backend: sends a fake LS task to the ML backend /predict endpoint.

Usage:
    # Direct to PaddleOCR (test conversion logic without ML backend running)
    python scripts/test_predict.py data/raw/fiscal_page_001.png

    # Via ML backend (test full integration)
    python scripts/test_predict.py data/raw/fiscal_page_001.png --ml-url http://localhost:9090

    # Custom PaddleOCR URL
    python scripts/test_predict.py data/raw/fiscal_page_001.png --paddleocr-url http://localhost:17000/parse
"""

import argparse
import json
import sys
from pathlib import Path

import httpx

# Add ml_backend to path for direct mode
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ml_backend"))


def test_via_paddleocr(image_path: Path, paddleocr_url: str) -> list[dict]:
    """Send image directly to PaddleOCR and convert locally."""
    from PIL import Image
    from convert import convert_parse_response

    # Get image dimensions
    with Image.open(image_path) as img:
        img_w, img_h = img.size

    # Send to PaddleOCR
    print(f"Sending {image_path.name} to PaddleOCR at {paddleocr_url}...")
    with open(image_path, "rb") as f:
        resp = httpx.post(
            paddleocr_url,
            files={"file": (image_path.name, f, "image/png")},
            timeout=120.0,
        )
    resp.raise_for_status()
    data = resp.json()

    if data.get("status") != "SUCCESS":
        print(f"PaddleOCR error: {data.get('error')}")
        return []

    print(f"PaddleOCR returned {len(data.get('results', []))} elements "
          f"in {data.get('processing_time_ms', 0):.0f}ms")

    # Convert
    return convert_parse_response(data, img_w, img_h)


def test_via_ml_backend(image_path: Path, ml_url: str) -> list[dict]:
    """Send a fake Label Studio task to the ML backend."""
    task = {
        "tasks": [{
            "id": 1,
            "data": {"image": f"/data/local-files/?d={image_path.name}"},
        }]
    }

    print(f"Sending task to ML backend at {ml_url}/predict...")
    resp = httpx.post(f"{ml_url}/predict", json=task, timeout=120.0)
    resp.raise_for_status()
    data = resp.json()

    results = data.get("results", [{}])
    return results[0].get("result", []) if results else []


def print_summary(ls_results: list[dict]):
    """Print a readable summary of the predictions."""
    # Group by region id
    regions: dict[str, dict] = {}
    for r in ls_results:
        rid = r["id"]
        if rid not in regions:
            regions[rid] = {"label": "", "bbox": "", "text": ""}
        if r["type"] == "rectanglelabels":
            labels = r["value"].get("rectanglelabels", [])
            regions[rid]["label"] = labels[0] if labels else "?"
            v = r["value"]
            regions[rid]["bbox"] = f"({v['x']:.1f}, {v['y']:.1f}, {v['width']:.1f}, {v['height']:.1f})"
        elif r["type"] == "textarea":
            texts = r["value"].get("text", [])
            regions[rid]["text"] = (texts[0][:60] + "...") if texts and len(texts[0]) > 60 else (texts[0] if texts else "")

    print(f"\n{'#':>3}  {'Label':<20}  {'BBox (x,y,w,h %)':<35}  {'Text preview'}")
    print("-" * 110)
    for i, (rid, info) in enumerate(regions.items(), 1):
        print(f"{i:>3}  {info['label']:<20}  {info['bbox']:<35}  {info['text']}")

    print(f"\nTotal: {len(regions)} regions, {len(ls_results)} LS result entries")


def main():
    parser = argparse.ArgumentParser(description="Test ML backend predictions")
    parser.add_argument("image", type=Path, help="Path to page image (PNG)")
    parser.add_argument("--paddleocr-url", default="http://localhost:17000/parse",
                        help="PaddleOCR parser URL")
    parser.add_argument("--ml-url", default=None,
                        help="ML backend URL (if set, tests via ML backend instead)")
    parser.add_argument("--json", action="store_true",
                        help="Print full JSON output")
    args = parser.parse_args()

    if not args.image.exists():
        print(f"Error: {args.image} not found")
        sys.exit(1)

    if args.ml_url:
        ls_results = test_via_ml_backend(args.image, args.ml_url)
    else:
        ls_results = test_via_paddleocr(args.image, args.paddleocr_url)

    if not ls_results:
        print("No predictions returned.")
        sys.exit(0)

    if args.json:
        print(json.dumps(ls_results, indent=2))
    else:
        print_summary(ls_results)


if __name__ == "__main__":
    main()
