# Prime UI

Desk design for the ERP: flat colors (no gradients), light and dark, and a left sidebar
with every workspace the user can open. It only adds CSS and JavaScript; no other app is changed.

## With Prime AI

The assistant belongs to `prime_ai`. This app only:

- makes it the home screen and adds its sidebar link, when `frappe.boot.prime_ai.available` is true
- styles its page (`assistant.css`)
- sends the `pui:language` event when the language changes, so the page redraws its text

Without `prime_ai`, or for a user who may not use it, the ERP opens on the normal workspace.

The folder is `Prime_ui`; the Python package and app name are `prime_ui`, because Frappe requires lowercase.
