FROM harbor.frt.vn/frt/python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Ho_Chi_Minh

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential libpq-dev curl \
    && rm -rf /var/lib/apt/lists/*

# Install from the single source of truth (services/requirements.txt) so the
# image can't drift from the code's imports (the hardcoded list previously
# omitted jsonschema/sse-starlette/langgraph and crashed at startup). Copy only
# the requirements file first so this heavy layer stays cached across code edits.
COPY services/requirements.txt /app/services/requirements.txt
# CPU-only torch first (pinned, == requirements.txt) so the requirements install below
# finds it satisfied and never resolves the CUDA wheel from PyPI.
RUN pip install --upgrade pip \
    && pip install --index-url https://download.pytorch.org/whl/cpu torch==2.14.1 \
    && pip install -r /app/services/requirements.txt

# Bake the KB embedding model into the image (readOnlyRootFilesystem: no runtime
# download). Model + revision pinned; HF_HUB_OFFLINE makes a config/model mismatch
# fail loud at first use instead of reaching out to the internet.
ARG EMBEDDING_MODEL=intfloat/multilingual-e5-base
ARG EMBEDDING_MODEL_REVISION=d128750597153bb5987e10b1c3493a34e5a4502a
ENV HF_HOME=/opt/hf
RUN python -c "import sys; from sentence_transformers import SentenceTransformer; SentenceTransformer(sys.argv[1], revision=sys.argv[2])" \
        "$EMBEDDING_MODEL" "$EMBEDDING_MODEL_REVISION" \
    && chmod -R a+rX /opt/hf
ENV HF_HUB_OFFLINE=1 \
    AGENTOPS_EMBEDDING_MODEL=$EMBEDDING_MODEL \
    AGENTOPS_EMBEDDING_MODEL_REVISION=$EMBEDDING_MODEL_REVISION

# Presidio NER requires a spaCy language model (baked in to avoid runtime download)
RUN python -m spacy download en_core_web_sm

RUN PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers playwright install chromium --with-deps
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers

COPY services /app/services
COPY templates /app/templates
COPY policies /app/policies
COPY scripts /app/scripts

# Ensure all files are readable by non-root user (pod runs as uid 1000)
RUN chmod -R a+rX /app

ENV PYTHONPATH=/app

EXPOSE 8000
CMD ["uvicorn", "services.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
