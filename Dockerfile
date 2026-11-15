# The Claude Code CLI binary comes from the separately built, tagged image katix-claude:<version> (see ./build.sh).
ARG CLAUDE_IMAGE=katix-claude:2.1.322
FROM ${CLAUDE_IMAGE} AS claude

FROM python:3.12-slim
COPY --from=claude /claude /usr/local/bin/claude
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
ARG WITH_VOICE=1
COPY requirements-voice.txt .
RUN if [ "$WITH_VOICE" = 1 ]; then pip install --no-cache-dir -r requirements-voice.txt; fi
COPY app/ ./app/
COPY migrations/ ./migrations/
ENV PYTHONPATH=/srv/app KATIX_MIGRATIONS_DIR=/srv/migrations KATIX_DATA_DIR=/data
RUN useradd -u 10001 -m katix && mkdir /data && chown katix /data
USER katix
EXPOSE 8470
CMD ["uvicorn","katix.main:create_app","--factory","--host","0.0.0.0","--port","8470","--no-server-header"]
