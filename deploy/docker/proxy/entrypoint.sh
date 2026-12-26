#!/bin/sh
set -eu
case "${APP_HOST:-}" in
  ''|*[!a-zA-Z0-9.-]*) echo 'APP_HOST must be an approved DNS hostname' >&2; exit 2;;
esac
test -s /run/secrets/tls_certificate
test -s /run/secrets/tls_private_key
# Substitute only this variable; retain nginx $host/$request_uri variables.
envsubst '${APP_HOST}' < /opt/proxy/nginx.conf.template > /tmp/nginx.conf
nginx -e /dev/stderr -p /tmp/ -t -c /tmp/nginx.conf
exec nginx -e /dev/stderr -p /tmp/ -c /tmp/nginx.conf -g 'daemon off;'
