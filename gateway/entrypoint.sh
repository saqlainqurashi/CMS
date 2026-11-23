#!/bin/sh
# Renders gateway/kong.template.yml -> /tmp/kong.yml with the shared JWT secret from the environment, then starts Kong.
set -eu
: "${JWT_SECRET_KEY:?JWT_SECRET_KEY is required}"
case "$JWT_SECRET_KEY" in
  *\"* | *\\* | *"
"*) echo "JWT_SECRET_KEY must not contain double quotes, backslashes or newlines" >&2; exit 1 ;;
esac
[ "${#JWT_SECRET_KEY}" -ge 32 ] || { echo "JWT_SECRET_KEY must be at least 32 characters" >&2; exit 1; }
umask 077
# index/substr (not gsub) so characters like & or \ in the secret are never interpreted
awk '{ i = index($0, "__JWT_SECRET_KEY__"); if (i) $0 = substr($0, 1, i - 1) ENVIRON["JWT_SECRET_KEY"] substr($0, i + 18) } 1' \
  /kong/kong.template.yml > /tmp/kong.yml
export KONG_DECLARATIVE_CONFIG=/tmp/kong.yml
exec /docker-entrypoint.sh kong docker-start
