#!/bin/bash
set -euo pipefail
B=/home/frappe/bench
cd $B
ALL_APPS=$(tr -d '\r' < /home/frappe/repo-sites/apps.txt)

bench_cmd() { (cd $B/sites && $B/env/bin/python -m frappe.utils.bench_helper frappe "$@"); }

mkdir -p sites logs
printf '%s\n' $ALL_APPS > sites/apps.txt
cp /home/frappe/repo-sites/apps.json sites/apps.json
# written before the build: the HR frontend reads socketio_port at build time
cat > sites/common_site_config.json <<JSON
{
 "db_host": "db",
 "redis_cache": "redis://redis:6379/0",
 "redis_queue": "redis://redis:6379/1",
 "redis_socketio": "redis://redis:6379/0",
 "default_site": "$SITE_NAME",
 "serve_default_site": true,
 "developer_mode": 1,
 "live_reload": true,
 "webserver_port": $WEB_PORT,
 "socketio_port": $SOCKETIO_PORT,
 "file_watcher_port": 6787,
 "server_script_enabled": true,
 "workers": {"ai": {"timeout": 900}}
}
JSON

# 1. Python and JavaScript packages, reinstalled only when a manifest changes
deps=$(cd apps && cat */pyproject.toml */setup.py */requirements.txt */package.json */yarn.lock hrms/frontend/{package.json,yarn.lock} hrms/roster/{package.json,yarn.lock} 2>/dev/null | sha256sum | cut -d' ' -f1)
rebuild=0
if [ "$(cat env/.deps 2>/dev/null)" != "$deps" ]; then
  echo "==> Installing Python packages"
  [ -x env/bin/python ] || python3 -m venv env
  env/bin/pip install -q --upgrade pip
  # a folder may be capitalized differently from its app name (apps/Prime_ui holds prime_ui)
  for app in $ALL_APPS; do env/bin/pip install -q -e "$(find apps -maxdepth 1 -iname "$app")"; done
  echo "==> Installing JavaScript packages"
  # hrms's postinstall also installs its frontend and roster packages
  for app in frappe erpnext hrms; do (cd apps/$app && yarn install --frozen-lockfile --network-timeout 600000); done
  echo "$deps" > env/.deps
  rebuild=1
fi

# 2. Assets, rebuilt when packages or front-end sources changed since the last build
if [ $rebuild = 0 ] && [ -f sites/.built ]; then
  changed=$(find apps/*/*/public apps/hrms/frontend/src apps/hrms/roster/src -type f -newer sites/.built \
    -not -path '*/dist/*' -not -path '*/node_modules/*' -not -path '*/public/frontend/*' -not -path '*/public/roster/*' -print -quit)
  [ -n "$changed" ] && rebuild=1
fi
if [ $rebuild = 1 ] || [ ! -f sites/.built ] || [ ! -f apps/frappe/frappe/public/dist/js/.built ]; then
  echo "==> Building assets"
  bench_cmd build
  touch sites/.built apps/frappe/frappe/public/dist/js/.built
fi

# 3. Site: create on first run, migrate afterwards
if [ ! -f "sites/$SITE_NAME/.ready" ]; then
  echo "==> Creating site $SITE_NAME"
  bench_cmd new-site "$SITE_NAME" --force --db-root-password "$DB_ROOT_PASSWORD" \
    --admin-password "$ADMIN_PASSWORD" --mariadb-user-host-login-scope='%'
  for app in $SITE_APPS; do bench_cmd --site "$SITE_NAME" install-app $app; done
  touch "sites/$SITE_NAME/.ready"
else
  echo "==> Migrating $SITE_NAME"
  bench_cmd --site "$SITE_NAME" migrate
  # adds apps that joined SITE_APPS after the site was created; installed ones are skipped
  bench_cmd --site "$SITE_NAME" install-app $SITE_APPS
fi
echo "==> Ready: http://localhost:$WEB_PORT"
