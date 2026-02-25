"""Label Studio Integration — task stats, annotation progress, guidance."""

import streamlit as st
from lib.config import LS_CONTAINER, LS_PROJECT_ID, LABEL_STUDIO_EXTERNAL_URL
from lib.docker_utils import get_container_status, get_ls_task_stats

st.header("Label Studio Integration")

# ── Container status ──
container = get_container_status(LS_CONTAINER)
if container.running:
    st.success(f"Label Studio container: **{container.status}** ({container.health})")
else:
    st.error(f"Label Studio container: **{container.status}**")
    st.warning("Start Label Studio: `make label-studio`")
    st.stop()

st.link_button("Open Label Studio", LABEL_STUDIO_EXTERNAL_URL, type="primary")

# ── Task statistics ──
st.subheader("Annotation Progress")

if st.button("Refresh Statistics"):
    st.session_state["ls_stats"] = get_ls_task_stats(LS_CONTAINER, LS_PROJECT_ID)

stats = st.session_state.get("ls_stats")
if stats is None:
    stats = get_ls_task_stats(LS_CONTAINER, LS_PROJECT_ID)
    st.session_state["ls_stats"] = stats

if "error" in stats:
    st.error(f"Could not query Label Studio: {stats['error']}")
else:
    c1, c2, c3 = st.columns(3)
    c1.metric("Total Tasks", stats["total"])
    c2.metric("Submitted", stats["submitted"])
    c3.metric("Pending", stats["pending"])

    total = max(stats["total"], 1)
    progress = stats["submitted"] / total
    st.progress(progress, text=f"{progress:.0%} annotated")

    if stats["pending"] > 0:
        st.info(f"""
**{stats['pending']} task(s)** still need annotation.

**Workflow:**
1. Open Label Studio (button above)
2. PaddleOCR predictions appear automatically when you open a task
3. Verify bounding boxes, labels, and text
4. Click **Submit** for each task
5. Return here and run the pipeline
        """)
    elif stats["total"] > 0:
        st.success("All tasks annotated! Ready to run the pipeline.")
