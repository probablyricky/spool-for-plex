FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SPOOL_DATA_DIR=/data

WORKDIR /app
COPY pyproject.toml setup.py setup.cfg README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir . \
    && useradd --create-home --uid 10001 spool \
    && mkdir -p /data \
    && chown -R spool:spool /data

USER spool
ENV SPOOL_IN_DOCKER=1
EXPOSE 8787
CMD ["spool-for-plex", "--host", "0.0.0.0", "--port", "8787"]
