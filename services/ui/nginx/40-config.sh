#!/bin/sh
# Write the API address at container start, so no URL is baked into the image (Desc M1).
set -eu
url="${API_BASE_URL:-/api}"
case "$url" in
  *[!A-Za-z0-9:/._-]*) echo "API_BASE_URL has unexpected characters" >&2; exit 1 ;;
esac
printf 'window.__ENV__ = { API_BASE_URL: "%s" };\n' "$url" > /usr/share/nginx/html/config.js
