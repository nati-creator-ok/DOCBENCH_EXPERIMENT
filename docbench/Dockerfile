FROM python:3.12-slim

RUN apt-get update && \
    apt-get install -y --no-install-recommends poppler-utils && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /workspace

COPY pyproject.toml .
RUN pip install --no-cache-dir PyMuPDF jsonschema

COPY scripts/ scripts/
COPY schemas/ schemas/

# Data is bind-mounted at runtime
VOLUME ["/workspace/data"]

ENTRYPOINT ["python"]
