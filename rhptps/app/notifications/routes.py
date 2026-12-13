"""
Notifications module.

Endpoints:
    GET  /api/notifications            - Rider, Driver, Admin (own notifications only)
    POST /api/notifications/mark-read  - Rider, Driver, Admin (marks all of theirs read)
"""
from flask import Blueprint, jsonify

from app.extensions import db
from app.models import Notification
from app.security import roles_required, current_identity

notifications_bp = Blueprint("notifications", __name__, url_prefix="/api/notifications")


@notifications_bp.get("")
@roles_required("rider", "driver", "admin")
def list_notifications():
    user_id, role = current_identity()
    items = (
        Notification.query.filter_by(recipient_role=role, recipient_id=user_id)
        .order_by(Notification.created_at.desc())
        .limit(50)
        .all()
    )
    return jsonify([{
        "notification_id": n.notification_id,
        "title": n.title,
        "message": n.message,
        "is_read": n.is_read,
        "created_at": n.created_at.isoformat() if n.created_at else None,
    } for n in items]), 200


@notifications_bp.post("/mark-read")
@roles_required("rider", "driver", "admin")
def mark_read():
    user_id, role = current_identity()
    Notification.query.filter_by(recipient_role=role, recipient_id=user_id, is_read=False).update(
        {"is_read": True}
    )
    db.session.commit()
    return jsonify({"detail": "Marked all as read"}), 200
