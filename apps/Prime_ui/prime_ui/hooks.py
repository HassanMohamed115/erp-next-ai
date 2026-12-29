app_name = "prime_ui"
app_title = "Prime UI"
app_publisher = "PRIME BRICKS"
app_description = "PRIME BRICKS desk design"
app_email = "dev@example.com"
app_license = "gpl-3.0"

# Frappe opens a user's only app after login. Listing the assistant as one more makes login open /app,
# which is the assistant. A user's own default workspace or default app still wins.
add_to_apps_screen = [
    {
        "name": "prime_ui",
        "logo": "/assets/prime_ui/images/assistant.svg",
        "title": "AI Assistant",
        "route": "/app",
        "has_permission": "prime_ui.api.has_assistant",
    }
]

app_include_css = [
    "/assets/prime_ui/css/fonts.css?v=2",
    "/assets/prime_ui/css/prime_ui.css?v=24",
    "/assets/prime_ui/css/advixs_manager.css?v=8",
    "/assets/prime_ui/css/assistant.css?v=8",
]
app_include_js = [
    "/assets/prime_ui/js/prime_ui.js?v=15",
    "/assets/prime_ui/js/advixs_manager.js?v=4",
    "/assets/prime_ui/js/shortcuts.js?v=2",
    "/assets/prime_ui/js/desk_language.js?v=3",
]
web_include_css = ["/assets/prime_ui/css/fonts.css?v=2", "/assets/prime_ui/css/prime_ui.css?v=24"]
