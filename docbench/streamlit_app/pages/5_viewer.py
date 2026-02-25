"""Annotation Viewer — image with bounding box overlay and region details."""

import json
import streamlit as st
from lib.config import RAW_DIR, ANNOTATIONS_DIR, CATEGORY_COLORS
from lib.drawing import draw_annotations

st.header("Annotation Viewer")

# ── Document selector ──
anno_files = sorted(ANNOTATIONS_DIR.glob("*.json")) if ANNOTATIONS_DIR.exists() else []

if not anno_files:
    st.info("No annotations found. Register and annotate some documents first.")
    st.stop()

selected = st.selectbox("Select document", [f.stem for f in anno_files])

if not selected:
    st.stop()

anno_path = ANNOTATIONS_DIR / f"{selected}.json"
with open(anno_path) as f:
    anno = json.load(f)

page_info = anno.get("page_info", {})
image_path = RAW_DIR / page_info.get("image_path", "")
layout_dets = anno.get("layout_dets", [])

if not layout_dets:
    st.warning("This document has no annotations (empty skeleton).")

# ── Sidebar controls ──
st.sidebar.subheader("Display Options")
show_labels = st.sidebar.checkbox("Show labels", value=True)
show_order = st.sidebar.checkbox("Show reading order", value=True)
opacity = st.sidebar.slider("Box opacity", 0, 255, 60)

all_cats = sorted(set(d["category_type"] for d in layout_dets))
selected_cats = st.sidebar.multiselect(
    "Filter categories", all_cats, default=all_cats,
)

filtered = [d for d in layout_dets if d["category_type"] in selected_cats]

# ── Image + details ──
col_img, col_detail = st.columns([2, 1])

with col_img:
    if image_path.exists() and filtered:
        annotated_img = draw_annotations(
            image_path, filtered, CATEGORY_COLORS,
            show_labels=show_labels, show_order=show_order,
            opacity=opacity,
        )
        st.image(annotated_img, use_container_width=True)
    elif image_path.exists():
        st.image(str(image_path), use_container_width=True)
    else:
        st.error(f"Image not found: {image_path}")

with col_detail:
    st.subheader("Page Info")
    st.json({
        "source_file": page_info.get("source_file"),
        "page_no": page_info.get("page_no"),
        "width": page_info.get("width"),
        "height": page_info.get("height"),
        "attributes": page_info.get("attributes", {}),
    })

    st.subheader(f"Regions ({len(filtered)})")
    for det in filtered:
        order = det.get("order", "?")
        cat = det["category_type"]
        with st.expander(f"#{order} {cat}", expanded=False):
            if det.get("text"):
                st.text_area(
                    "Text", det["text"], height=100, disabled=True,
                    key=f"txt_{det.get('anno_id', id(det))}",
                )
            if det.get("html"):
                st.markdown("**Table HTML:**")
                st.html(det["html"])
            poly = det.get("poly", [])
            st.caption(
                f"Poly: [{', '.join(f'{v:.0f}' for v in poly)}]"
            )
            if det.get("attribute"):
                st.json(det["attribute"])
