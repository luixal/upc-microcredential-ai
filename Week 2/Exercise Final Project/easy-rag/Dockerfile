FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Run as a non-root user (NFR-2).
RUN groupadd --system --gid 1000 easyrag \
    && useradd --system --uid 1000 --gid easyrag --no-create-home easyrag \
    && mkdir -p /app/data \
    && chown easyrag:easyrag /app/data

# Dependencies first so code changes do not invalidate the install layer.
COPY pyproject.toml README.md ./
# The vendored course utility, installed before the app that depends on it.
COPY libs ./libs
RUN pip install ./libs/collections-manager
COPY app ./app
RUN pip install .

COPY web ./web

USER easyrag

# Host and port come from HOST / PORT environment variables (see app/__main__.py).
CMD ["python", "-m", "app"]