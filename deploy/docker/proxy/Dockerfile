ARG NGINX_BASE
FROM ${NGINX_BASE}
ARG APP_VERSION
ARG SOURCE_REVISION
ARG SOURCE_SHA256
LABEL org.opencontainers.image.title="LingaaSys360 HTTPS proxy" \
    org.opencontainers.image.version="${APP_VERSION}" \
    org.opencontainers.image.revision="${SOURCE_REVISION}" \
    io.lingaasys360.source.sha256="${SOURCE_SHA256}"
COPY deploy/docker/proxy/nginx.conf.template /opt/proxy/nginx.conf.template
COPY --chmod=0555 deploy/docker/proxy/entrypoint.sh /opt/proxy/entrypoint.sh
RUN sed -i 's/\r$//' /opt/proxy/entrypoint.sh
USER 10001:10001
EXPOSE 8080 8443
ENTRYPOINT ["/opt/proxy/entrypoint.sh"]
