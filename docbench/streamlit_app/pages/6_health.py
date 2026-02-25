"""System Health — Docker container status and HTTP health checks."""

import streamlit as st
import httpx
from lib.config import (
    ML_BACKEND_URL, PADDLEOCR_URL, PADDLEOCR_EXTERNAL_URL,
    LABEL_STUDIO_EXTERNAL_URL,
)
from lib.docker_utils import get_container_status

st.header("System Health")


def check_http(url: str, timeout: float = 5.0) -> dict:
    """Check an HTTP health endpoint."""
    try:
        resp = httpx.get(url, timeout=timeout)
        try:
            body = resp.json()
        except Exception:
            body = resp.text[:200]
        return {"status": "UP", "code": resp.status_code, "body": body}
    except httpx.ConnectError:
        return {"status": "DOWN", "error": "Connection refused"}
    except httpx.TimeoutException:
        return {"status": "DOWN", "error": "Timeout"}
    except Exception as e:
        return {"status": "DOWN", "error": str(e)}


# ── Docker Containers ──
st.subheader("Docker Containers")

containers = [
    ("docbench-label-studio-1", "Label Studio", "8080"),
    ("docbench-ml-backend-1", "ML Backend", "9090"),
    ("parser_paddleocr", "PaddleOCR Parser", "17000"),
]

for name, label, port in containers:
    cs = get_container_status(name)
    if cs.running:
        health = f" ({cs.health})" if cs.health != "none" else ""
        st.success(f"**{label}** — `{name}` — Port {port} — {cs.status}{health}")
    else:
        st.error(f"**{label}** — `{name}` — {cs.status}")

# ── HTTP Health Checks ──
st.subheader("Service Health Endpoints")

if st.button("Run Health Checks"):
    checks = [
        ("ML Backend", f"{ML_BACKEND_URL}/health"),
        ("PaddleOCR", f"{PADDLEOCR_URL}/health"),
    ]
    for svc, url in checks:
        result = check_http(url)
        if result["status"] == "UP":
            st.success(f"**{svc}** ({url}): UP")
            if isinstance(result.get("body"), dict):
                st.json(result["body"])
        else:
            st.error(f"**{svc}** ({url}): {result.get('error', 'DOWN')}")

# ── Service URLs ──
st.subheader("Service URLs")
st.table([
    {"Service": "Label Studio", "URL": LABEL_STUDIO_EXTERNAL_URL},
    {"Service": "ML Backend", "URL": "http://localhost:9090"},
    {"Service": "PaddleOCR", "URL": PADDLEOCR_EXTERNAL_URL},
    {"Service": "Streamlit UI", "URL": "http://localhost:8501"},
])
