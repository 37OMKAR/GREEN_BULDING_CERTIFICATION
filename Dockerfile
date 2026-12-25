# For bit-for-bit rebuilds pin the base image by digest: --build-arg PYTHON_IMAGE=python:3.13-slim@sha256:...
ARG PYTHON_IMAGE=python:3.13-slim
FROM ${PYTHON_IMAGE}
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv
RUN useradd --system --uid 10001 --no-create-home --home-dir /nonexistent app && mkdir -p /data/uploads && chown -R app /data
# Exact, hash-checked versions (see requirements.lock for how to regenerate it).
COPY requirements.lock .
RUN pip install --require-hashes -r requirements.lock
COPY . .
RUN python -m compileall -q app migrations
# The code stays owned by root, so the app cannot change it; only /data is writable.
# Safe by default: without real settings the app refuses to start. For a local try-out: docker run -e APP_ENV=development -p 8000:8000 IMAGE
ENV APP_ENV=production DATABASE_URL=sqlite:////data/app.db UPLOAD_DIR=/data/uploads
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status==200 else 1)"
CMD ["sh", "scripts/start.sh"]
