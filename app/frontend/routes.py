"""
Presentation layer (Section 4.6) — a real multi-page app. Each screen
is its own Flask route rendering its own template (extending either
auth_layout.html for login/register or dash_layout.html's sidebar
shell for everything else), so navigating between screens is an
ordinary browser navigation, not client-side view-swapping.

Which role a page belongs to is a property of the route itself (e.g.
/admin is inherently an admin page) — each render_template call below
passes that role plus a nav config, and dash_layout.html's inline
guard script compares it against the role actually stored in
localStorage, redirecting to /login on any mismatch before the page
paints.
"""
from flask import Blueprint, render_template
from markupsafe import Markup

frontend_bp = Blueprint("frontend", __name__)

# ---- icon helper (registered as a Jinja global in app/__init__.py) --------

_ICON_PATHS = {
    "car": '<path d="M3 12l1.5-4.5A2 2 0 0 1 6.4 6h11.2a2 2 0 0 1 1.9 1.5L21 12M4 12h16v5a1 1 0 0 1-1 1h-1a1 1 0 0 1-1-1v-1H7v1a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1v-5z"/><circle cx="7.5" cy="12.5" r="1"/><circle cx="16.5" cy="12.5" r="1"/>',
    "receipt": '<path d="M6 3h12v18l-2.5-1.5L13 21l-2.5-1.5L8 21l-2-1.5V3z"/><path d="M9 8h6M9 12h6M9 16h3"/>',
    "history": '<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/><path d="M12 8v4l3 2"/>',
    "grid": '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    "shield": '<path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6l7-3z"/>',
    "wallet": '<rect x="3" y="6" width="18" height="13" rx="2"/><path d="M3 10h18"/><circle cx="16.5" cy="14.5" r="1"/>',
    "list": '<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.5" cy="6" r="1"/><circle cx="3.5" cy="12" r="1"/><circle cx="3.5" cy="18" r="1"/>',
    "logout": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5"/><path d="M21 12H9"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "bell": '<path d="M6 8a6 6 0 0 1 12 0c0 4 1.5 6 2 7H4c.5-1 2-3 2-7"/><path d="M10 20a2 2 0 0 0 4 0"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 0 1 4.8 1c0 1.5-2.3 1.8-2.3 3.5"/><circle cx="12" cy="17" r="0.6" fill="currentColor"/>',
    "bank": '<path d="M4 10l8-5 8 5"/><path d="M5 10v9M9 10v9M15 10v9M19 10v9"/><path d="M4 19h16"/>',
}


def icon_svg(name, size=20):
    inner = _ICON_PATHS.get(name, "")
    return Markup(
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="currentColor" stroke-width="1.7" stroke-linecap="round" '
        f'stroke-linejoin="round">{inner}</svg>'
    )


# ---- sidebar nav config, one list per role --------------------------------

NAV = {
    "rider": [
        {"key": "ride", "href": "/ride", "label": "Book a Ride", "icon": "car"},
        {"key": "receipts", "href": "/receipts", "label": "Receipts", "icon": "receipt"},
        {"key": "history", "href": "/history", "label": "Trip History", "icon": "history"},
    ],
    "driver": [
        {"key": "driver-overview", "href": "/driver", "label": "Overview", "icon": "grid"},
        {"key": "driver-trips", "href": "/driver/trips", "label": "Trip History", "icon": "history"},
    ],
    "admin": [
        {"key": "admin-overview", "href": "/admin", "label": "Overview", "icon": "grid"},
        {"key": "admin-fraud", "href": "/admin/fraud-alerts", "label": "Fraud Alerts", "icon": "shield"},
        {"key": "admin-payouts", "href": "/admin/payouts", "label": "Payouts", "icon": "wallet"},
        {"key": "admin-transactions", "href": "/admin/transactions", "label": "Transactions", "icon": "list"},
        {"key": "admin-support", "href": "/admin/support-tickets", "label": "Support Tickets", "icon": "help"},
    ],
}


def _dash(template, role, active, **ctx):
    return render_template(template, role=role, active=active, nav=NAV[role], **ctx)


# ---- public pages -----------------------------------------------------------

@frontend_bp.get("/")
def root():
    return render_template("welcome.html")


@frontend_bp.get("/login")
def login_page():
    return render_template("login.html")


@frontend_bp.get("/register")
def register_page():
    return render_template("register.html")


@frontend_bp.get("/support")
def support_page():
    return render_template("support.html")


# ---- rider pages --------------------------------------------------------------

@frontend_bp.get("/ride")
def ride_page():
    return _dash("ride.html", "rider", "ride")


@frontend_bp.get("/payment-result")
def payment_result_page():
    return _dash("payment_result.html", "rider", "ride")


@frontend_bp.get("/receipts")
def receipts_page():
    return _dash("receipts.html", "rider", "receipts")


@frontend_bp.get("/history")
def history_page():
    return _dash("history.html", "rider", "history")


# ---- driver pages ---------------------------------------------------------------

@frontend_bp.get("/driver")
def driver_overview_page():
    return _dash("driver_overview.html", "driver", "driver-overview")


@frontend_bp.get("/driver/trips")
def driver_trips_page():
    return _dash("driver_trips.html", "driver", "driver-trips")


# ---- admin pages -------------------------------------------------------------------

@frontend_bp.get("/admin")
def admin_overview_page():
    return _dash("admin_overview.html", "admin", "admin-overview")


@frontend_bp.get("/admin/fraud-alerts")
def admin_fraud_page():
    return _dash("admin_fraud.html", "admin", "admin-fraud")


@frontend_bp.get("/admin/payouts")
def admin_payouts_page():
    return _dash("admin_payouts.html", "admin", "admin-payouts")


@frontend_bp.get("/admin/transactions")
def admin_transactions_page():
    return _dash("admin_transactions.html", "admin", "admin-transactions")


@frontend_bp.get("/admin/support-tickets")
def admin_support_page():
    return _dash("admin_support.html", "admin", "admin-support")
