FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8080 \
    BROADSHEET_TRUST_PROXY=1 \
    BROADSHEET_TRUSTED_PROXY_HOPS=1 \
    BROADSHEET_RATE_LIMIT_RPM=30 \
    BROADSHEET_MAX_CONCURRENT_REQUESTS=20

RUN useradd --create-home --uid 10001 broadsheet
WORKDIR /app

COPY skills/broadsheet /app/skills/broadsheet
COPY LICENSE PRIVACY.md TERMS.md /app/

RUN chown -R broadsheet:broadsheet /app
USER broadsheet

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD python3 -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8080\")}/health', timeout=3)"

CMD ["python3", "skills/broadsheet/scripts/mcp_server.py", "--transport", "http"]
