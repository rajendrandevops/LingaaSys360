ARG PYTHON_BASE
FROM ${PYTHON_BASE} AS dependencies
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1
COPY deploy/docker/backend/requirements.lock /tmp/requirements.lock
RUN python -m venv /opt/venv && /opt/venv/bin/pip install \
    --no-cache-dir --require-hashes --only-binary=:all: -r /tmp/requirements.lock

FROM ${PYTHON_BASE} AS runtime
ARG APP_VERSION
ARG SOURCE_REVISION
ARG SOURCE_SHA256
LABEL org.opencontainers.image.title="LingaaSys360 API" \
    org.opencontainers.image.version="${APP_VERSION}" \
    org.opencontainers.image.revision="${SOURCE_REVISION}" \
    io.lingaasys360.source.sha256="${SOURCE_SHA256}"
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /opt/api
COPY --from=dependencies /opt/venv /opt/venv
COPY apps/api/app ./app
COPY apps/api/alembic.ini ./alembic.ini
COPY apps/api/migrations/versions ./migrations/versions
# Image-only injected-connection environment; repository migration env is untouched.
COPY deploy/docker/backend/migration_env.py ./migrations/env.py
COPY deploy/docker/backend/entrypoint.py deploy/docker/backend/migrate.py deploy/docker/backend/origin_policy.py /opt/deploy/
USER 10001:10001
EXPOSE 8000
ENTRYPOINT ["/opt/venv/bin/python", "-I", "-B", "/opt/deploy/entrypoint.py"]
CMD ["serve"]
