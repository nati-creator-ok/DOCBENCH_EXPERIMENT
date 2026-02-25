#!/usr/bin/env python3
"""DocBench Streamlit UI — entry point."""

import streamlit as st

st.set_page_config(
    page_title="DocBench",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Side-effect: sets up sys.path so scripts/ are importable
import lib.config  # noqa: E402, F401

upload_page = st.Page("pages/1_upload.py", title="Upload & Register", icon="\U0001F4E4")
workflow_page = st.Page("pages/2_workflow.py", title="Pipeline Workflow", icon="\U0001F504")
ls_page = st.Page("pages/3_label_studio.py", title="Label Studio", icon="\U0001F3F7")
dataset_page = st.Page("pages/4_dataset.py", title="Dataset Browser", icon="\U0001F4C1")
viewer_page = st.Page("pages/5_viewer.py", title="Annotation Viewer", icon="\U0001F50D")
health_page = st.Page("pages/6_health.py", title="System Health", icon="\U00002705")

nav = st.navigation({
    "Pipeline": [upload_page, workflow_page, ls_page],
    "Data": [dataset_page, viewer_page],
    "System": [health_page],
})

nav.run()
