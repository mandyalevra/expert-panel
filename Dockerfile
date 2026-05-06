# =====================================================================
# Stage 1: build the React frontend
# =====================================================================
FROM node:20-alpine AS web-build
WORKDIR /web

# Install deps first (better layer caching).
# We deliberately do NOT copy package-lock.json — local Node 24 / npm 11
# generates a lockfile (lockfileVersion 4) that the image's npm 10 cannot
# parse ("Invalid Version" error). Resolving from package.json alone is
# fine for our small dep set; reproducibility comes from the Dockerfile +
# the immutable image tag.
COPY web/package.json ./
RUN npm install --no-audit --no-fund

# Build
COPY web/ ./
RUN npm run build
# Output: /web/dist/

# =====================================================================
# Stage 2: Python runtime (FastAPI + agents + frontend static files)
# =====================================================================
FROM python:3.11-slim
WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# System deps for spaCy/torch wheels and pdfplumber
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Install CPU-only torch FIRST. sentence-transformers depends on torch;
# without this it would pull the ~2GB CUDA build by default.
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch

# Now project deps. Python-multipart is a runtime dep of FastAPI for
# multipart uploads; included in requirements.txt.
COPY requirements.txt .
RUN pip install -r requirements.txt

# Pre-download models so cold starts don't trigger network fetches.
RUN python -m spacy download en_core_web_sm
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"

# App code
COPY agents/ ./agents/
COPY core/ ./core/
COPY evals/ ./evals/
COPY modes/ ./modes/
COPY server.py ./

# Frontend build artifacts from stage 1
COPY --from=web-build /web/dist ./web/dist

# Cloud Run injects $PORT (default 8080); listen on 0.0.0.0
ENV PORT=8080
EXPOSE 8080

# Single uvicorn worker — our rate-limit state is in-memory so we want one
# process. Cloud Run's concurrency limit will queue additional concurrent
# requests within the same instance.
CMD exec uvicorn server:app --host 0.0.0.0 --port ${PORT}
