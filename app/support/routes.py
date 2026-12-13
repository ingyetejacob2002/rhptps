"""
Support module. Deliberately public (no auth) — the whole point is
that a suspended rider, who is blocked from logging in, still has a
way to reach the platform.

Endpoints:
    POST /api/support  - Public - submit a support request
"""
import re

from flask import Blueprint, jsonify, request

from app.extensions import db
from app.models import SupportTicket

support_bp = Blueprint("support", __name__, url_prefix="/api/support")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
VALID_REASONS = {"suspended", "payment", "other"}


@support_bp.post("")
def submit_ticket():
    data = request.get_json(silent=True) or {}
    errors = []

    if not data.get("full_name"):
        errors.append("full_name is required")
    if not data.get("email") or not EMAIL_RE.match(data.get("email", "")):
        errors.append("a valid email is required")
    if not data.get("message") or len(data.get("message", "").strip()) < 5:
        errors.append("message must be at least 5 characters")
    reason = data.get("reason", "other")
    if reason not in VALID_REASONS:
        errors.append("reason must be one of " + ", ".join(sorted(VALID_REASONS)))

    if errors:
        return jsonify({"detail": "Validation failed", "errors": errors}), 400

    ticket = SupportTicket(
        full_name=data["full_name"],
        email=data["email"],
        reason=reason,
        message=data["message"].strip(),
    )
    db.session.add(ticket)
    db.session.commit()

    return jsonify({"detail": "Support request received", "ticket_id": ticket.ticket_id}), 201
