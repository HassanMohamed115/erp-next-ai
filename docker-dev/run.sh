#!/bin/bash
set -euo pipefail
B=/home/frappe/bench
case "$1" in
  socketio) cd $B && exec node apps/frappe/socketio.js ;;
  web)      set -- serve --port "$WEB_PORT" ;;
  *)        set -- "$1" ;;
esac
cd $B/sites
exec $B/env/bin/python -m frappe.utils.bench_helper frappe "$@"
