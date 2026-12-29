app_name = "prime_ai"
app_title = "Prime AI"
app_publisher = "PRIME BRICKS"
app_description = "AI assistant inside ERPNext Desk"
app_email = "dev@example.com"
app_license = "gpl-3.0"
required_apps = ["erpnext"]

app_include_js = "prime_ai.bundle.js"
app_include_css = "prime_ai.bundle.css"
extend_bootinfo = ["prime_ai.boot.add"]

after_install = "prime_ai.install.after_install"

scheduler_events = {
	"daily": ["prime_ai.maintenance.delete_old_conversations"],
	"hourly": ["prime_ai.maintenance.expire_old_actions"],
}
