#!/bin/bash
# Replaces the local site's data with a backup placed in docker-dev/backups/
set -euo pipefail
B=/home/frappe/bench
D=$B/docker-dev/backups
db=$(ls $D/*database.sql.gz | tail -1)
config=$(ls $D/*site_config_backup.json | tail -1)
bench_cmd() { (cd $B/sites && $B/env/bin/python -m frappe.utils.bench_helper frappe "$@"); }

bench_cmd --site "$SITE_NAME" --force restore "$db" --db-root-password "$DB_ROOT_PASSWORD"
# without the original key, saved passwords and API secrets cannot be decrypted
key=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1])).get('encryption_key',''))" "$config")
[ -n "$key" ] && bench_cmd --site "$SITE_NAME" set-config encryption_key "$key"
# a copy of real data must not send mail, call webhooks or run scheduled jobs
bench_cmd --site "$SITE_NAME" set-config -p pause_scheduler 1
bench_cmd --site "$SITE_NAME" mariadb <<SQL
SET SQL_SAFE_UPDATES=0;
UPDATE \`tabEmail Account\` SET enable_outgoing=0, enable_incoming=0;
UPDATE \`tabWebhook\` SET enabled=0;
SQL
bench_cmd --site "$SITE_NAME" migrate
bench_cmd --site "$SITE_NAME" set-admin-password "$ADMIN_PASSWORD"
echo "Restored. Restart with: docker compose restart"
