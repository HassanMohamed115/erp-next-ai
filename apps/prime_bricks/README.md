# Prime Bricks

PRIME BRICKS customizations, without business data: custom record types, custom fields, field
settings, form scripts, role permissions, three workspaces, name and logo.

A new `docker-dev` site installs it automatically. For a site that already exists:

```powershell
docker compose exec web bash -c "cd sites && python -m frappe.utils.bench_helper frappe --site erp.localhost install-app prime_bricks"
```

## Changing a customization

1. Change it in the browser.
2. For a new record, add its name to `fixtures` in `prime_bricks/hooks.py`.
3. Export, review the diff, and commit:

```powershell
docker compose exec web bash -c "cd sites && python -m frappe.utils.bench_helper frappe --site erp.localhost export-fixtures --app prime_bricks"
```

Not included on purpose: server scripts, print formats, web pages, terms, login providers, users and
any business records. Do not import those from the old database; it contained malicious entries.
