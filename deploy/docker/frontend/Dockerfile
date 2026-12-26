ARG NODE_BASE
ARG NGINX_BASE
FROM ${NODE_BASE} AS build
WORKDIR /build
COPY package.json package-lock.json ./
COPY apps/web/package.json ./apps/web/package.json
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY apps/web ./apps/web
ENV VITE_API_BASE_URL=/api/v1
RUN npm run build --workspace @lingaasys360/web

FROM ${NGINX_BASE} AS runtime
ARG APP_VERSION
ARG SOURCE_REVISION
ARG SOURCE_SHA256
LABEL org.opencontainers.image.title="LingaaSys360 frontend" \
    org.opencontainers.image.version="${APP_VERSION}" \
    org.opencontainers.image.revision="${SOURCE_REVISION}" \
    io.lingaasys360.source.sha256="${SOURCE_SHA256}"
COPY deploy/docker/frontend/nginx.conf /etc/nginx/nginx.conf
COPY --from=build /build/apps/web/dist /usr/share/nginx/html
USER 10001:10001
EXPOSE 8080
ENTRYPOINT ["nginx", "-e", "/dev/stderr", "-p", "/tmp/"]
CMD ["-g", "daemon off;"]
