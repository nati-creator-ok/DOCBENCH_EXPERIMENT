"""Bounding box overlay rendering using Pillow."""

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


def _hex_to_rgb(color_hex: str) -> tuple:
    """Parse '#RRGGBB' to (R, G, B)."""
    return (
        int(color_hex[1:3], 16),
        int(color_hex[3:5], 16),
        int(color_hex[5:7], 16),
    )


def draw_annotations(
    image_path: Path,
    layout_dets: list,
    category_colors: dict,
    show_labels: bool = True,
    show_order: bool = True,
    opacity: int = 60,
) -> Image.Image:
    """Draw bounding boxes on a page image.

    Args:
        image_path: Path to the PNG page image.
        layout_dets: Annotation dicts with 'poly', 'category_type', 'order'.
        category_colors: Map of category_type -> hex color string.
        show_labels: Draw category labels on boxes.
        show_order: Draw reading order numbers on boxes.
        opacity: Fill opacity (0-255) for the box interior.

    Returns:
        PIL Image with overlays drawn.
    """
    img = Image.open(image_path).convert("RGBA")
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 18
        )
    except (OSError, IOError):
        font = ImageFont.load_default()

    for det in layout_dets:
        poly = det.get("poly", [])
        if len(poly) != 8:
            continue

        cat = det.get("category_type", "unknown")
        r, g, b = _hex_to_rgb(category_colors.get(cat, "#888888"))

        points = [(poly[i], poly[i + 1]) for i in range(0, 8, 2)]
        draw.polygon(points, fill=(r, g, b, opacity), outline=(r, g, b, 255))

        if show_labels or show_order:
            x_min = min(p[0] for p in points)
            y_min = min(p[1] for p in points)

            parts = []
            if show_order and det.get("order"):
                parts.append(str(det["order"]))
            if show_labels:
                parts.append(cat)
            label = " | ".join(parts)

            ty = max(y_min - 22, 0)
            bbox = draw.textbbox((x_min, ty), label, font=font)
            draw.rectangle(bbox, fill=(r, g, b, 200))
            draw.text((x_min, ty), label, fill=(255, 255, 255, 255), font=font)

    return Image.alpha_composite(img, overlay).convert("RGB")
