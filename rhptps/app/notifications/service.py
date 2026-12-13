"""
Notification service — creates in-app notifications. Used by the
confirmed-fraud workflow to alert the driver on that trip immediately
(no push/SMS infrastructure is in scope, so "immediately" means
available on their next dashboard load / poll, per Section 4.9 scope
limitations).
"""
from app.extensions import db
from app.models import Notification


def notify(recipient_role: str, recipient_id: str, title: str, message: str) -> Notification:
    n = Notification(
        recipient_role=recipient_role,
        recipient_id=recipient_id,
        title=title,
        message=message,
    )
    db.session.add(n)
    db.session.commit()
    return n
