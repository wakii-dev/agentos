# llm-sim — tiny OpenAI-compatible server for PLATFORM perf testing (perf only).
# Build locally:  docker build -f tools/llm_sim/Dockerfile -t llm-sim:dev .
# (build context = repo root, so the tools/ package is copied in.)
FROM harbor.frt.vn/frt/python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Ho_Chi_Minh

WORKDIR /app

# Deps first so the layer caches across code edits (tiny: fastapi + uvicorn +
# prometheus-client — no build-essential needed, all wheels).
COPY tools/llm_sim/requirements.txt /app/tools/llm_sim/requirements.txt
RUN pip install --upgrade pip \
    && pip install -r /app/tools/llm_sim/requirements.txt

# The package (import path tools.llm_sim.app:app). __init__.py makes tools a pkg.
COPY tools/__init__.py /app/tools/__init__.py
COPY tools/llm_sim /app/tools/llm_sim

# readOnlyRootFilesystem-friendly: all files world-readable, runs as non-root.
RUN chmod -R a+rX /app
USER 1000

ENV PYTHONPATH=/app
EXPOSE 8000

# Default behaviour is overridden per perf run via SIM_* env (values-perf.yaml /
# kubectl set env). Documented SIM_* vars: see tools/llm_sim/config.py.
CMD ["uvicorn", "tools.llm_sim.app:app", "--host", "0.0.0.0", "--port", "8000"]
