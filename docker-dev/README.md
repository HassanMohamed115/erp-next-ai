# Local development

Needs Git and Docker Desktop. Nothing else is installed on your computer.

## First run

```powershell
git clone -c core.autocrlf=false -c core.longpaths=true https://github.com/HassanMohamed18/erp-next.git
```
```powershell
Set-Location erp-next\docker-dev
```
```powershell
Copy-Item .env.example .env
```

Edit `.env` and set your own passwords, then:

```powershell
docker compose up -d --build
```

The first run downloads packages, builds the assets and creates an empty site. Follow it with:

```powershell
docker compose logs -f setup
```

When it prints `Ready`, open http://localhost:8020 and log in as `Administrator` with your `ADMIN_PASSWORD`.
Complete the setup wizard once. Background jobs from the scheduler start after that.

## Daily use

Run these from `docker-dev`.

| Task | Command |
|---|---|
| Start | `docker compose up -d` |
| Stop | `docker compose stop` |
| After `git pull` or switching branch | `docker compose up -d --force-recreate` |
| After editing Python | `docker compose restart web worker ai-worker scheduler` |
| Logs | `docker compose logs -f web` |
| Frappe commands | `docker compose exec web bash -c "cd sites && python -m frappe.utils.bench_helper frappe --site erp.localhost console"` |
| Delete the local site and start over | `docker compose down -v` |

`up` reinstalls packages, rebuilds assets and migrates the database when needed.
JavaScript and style changes are rebuilt by the `watch` service. Refresh the browser.
The HR mobile and roster pages (`hrms/frontend`, `hrms/roster`) are rebuilt on the next `up`.

## The AI assistant

1. Put `ANTHROPIC_API_KEY=...` in `.env`, then run `docker compose up -d --force-recreate`. This also installs
   `prime_ai` on a site created before it was added.
2. The assistant is on by default, for System Managers only. Open **AI Settings** to add roles, review the record
   types, or turn it off.

To use OpenAI instead, set `PRIME_AI_MODEL=openai` and `OPENAI_API_KEY=...`, then run the same command.

Only the `ai-worker` service gets the keys. The account behind the key needs credit, or every answer fails.

## Sharing changes through pull requests

Each developer has a separate database, so only files travel between you.

- `developer_mode` is on: changes to an app's own DocTypes are written to its files. Commit them.
- Custom fields and property changes made in the browser are **not** written to files. Export them with
  *Customize Form → Export Customizations*, or add them as fixtures in an app.
- Never commit `.env`, database backups or anything from `sites/`.

## Restoring a data backup

Only if you are allowed to hold real data. Put these two files in `docker-dev/backups/`:
`*database.sql.gz` and `*site_config_backup.json`. Then:

```powershell
docker compose exec web bash docker-dev/restore.sh
```
```powershell
docker compose restart
```

This replaces your local database, turns off email, webhooks and the scheduler,
and sets the Administrator password to your `ADMIN_PASSWORD`. Uploaded files are not restored.

## Not for servers

This runs a development server with a debugger. Do not use it in production.
