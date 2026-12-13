"""
Admin monitoring module (Section 4.3.6). Read access to transaction
volume / open fraud alerts and write access to the fraud-review
workflow, gated entirely by role='admin' (RBAC, Section 3.14). The
role_level tier (support / fraud-review / super-admin) is modelled on
the Admin account but this project's endpoints only enforce the
coarse-grained admin/non-admin boundary the test cases in Section 3.16
exercise; role_level is available for a finer-grained policy to be
layered on later without a schema change.

Endpoints (Section 4.5):
    GET   /api/admin/fraud-alerts       - Admin
    PATCH /api/admin/fraud-alerts/<id>  - Admin
    GET   /api/admin/payouts            - Admin
"""
from flask import Blueprint, jsonify, request

from app.extensions import db
from app.models import FraudAlert, Transaction, Payment, Ride, Driver, User, SupportTicket, utcnow
from app.security import roles_required, current_identity
from app.email import send_email
from app.notifications.service import notify

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")

VALID_REVIEW_STATUSES = {"open", "under_review", "cleared", "confirmed_fraud"}


@admin_bp.get("/fraud-alerts")
@roles_required("admin")
def list_fraud_alerts():
    status_filter = request.args.get("status", "open")
    query = FraudAlert.query
    if status_filter != "all":
        query = query.filter_by(review_status=status_filter)
    alerts = query.order_by(FraudAlert.created_at.desc()).all()
    return jsonify([{
        "alert_id": a.alert_id,
        "transaction_id": a.transaction_id,
        "risk_score": str(a.risk_score),
        "rule_triggered": a.rule_triggered,
        "review_status": a.review_status,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    } for a in alerts]), 200


@admin_bp.patch("/fraud-alerts/<alert_id>")
@roles_required("admin")
def update_fraud_alert(alert_id):
    alert = FraudAlert.query.get_or_404(alert_id)
    data = request.get_json(silent=True) or {}
    new_status = data.get("review_status")

    if new_status not in VALID_REVIEW_STATUSES:
        return jsonify({
            "detail": "review_status must be one of " + ", ".join(sorted(VALID_REVIEW_STATUSES))
        }), 400

    admin_id, _role = current_identity()
    was_already_confirmed = alert.review_status == "confirmed_fraud"
    alert.review_status = new_status
    alert.reviewed_by = admin_id
    db.session.commit()

    consequences = None
    if new_status == "confirmed_fraud" and not was_already_confirmed:
        consequences = _apply_confirmed_fraud_consequences(alert)

    response = {
        "alert_id": alert.alert_id,
        "review_status": alert.review_status,
        "reviewed_by": alert.reviewed_by,
    }
    if consequences:
        response["consequences"] = consequences
    return jsonify(response), 200


def _apply_confirmed_fraud_consequences(alert: FraudAlert) -> dict:
    """
    What happens when an admin confirms a fraud alert:
      1. The rider on that trip is suspended (blocked from logging in
         or booking further rides) and emailed, telling them to
         contact support.
      2. The driver on that trip is notified immediately (in-app).
    """
    transaction = alert.transaction
    ride = transaction.payment.ride
    rider = ride.rider
    driver = ride.driver

    rider.is_suspended = True
    rider.suspended_at = utcnow()
    rider.suspended_reason = f"Confirmed fraud on transaction {transaction.transaction_id}"
    db.session.commit()

    email_log = send_email(
        to_email=rider.email,
        subject="Your RHPTPS account has been suspended",
        body=(
            f"Hi {rider.full_name},\n\n"
            "We've detected suspicious activity on your account and it has "
            "been suspended as a precaution. If you believe this is a "
            "mistake, please contact support to have it reviewed.\n\n"
            "— RHPTPS Trust & Safety"
        ),
    )

    notify(
        recipient_role="driver",
        recipient_id=driver.driver_id,
        title="Fraud confirmed on a recent trip",
        message=(
            f"A trip you completed (ride {ride.ride_id[:8]}\u2026) was "
            "confirmed as fraudulent by our team. The rider's account has "
            "been suspended. No action is needed from you."
        ),
    )

    return {
        "rider_suspended": True,
        "rider_email_status": email_log.status,
        "driver_notified": True,
    }


@admin_bp.get("/payouts")
@roles_required("admin")
def list_payouts():
    """
    Driver payout view: aggregates captured payments per driver into
    pending vs settled buckets. 'settled' means a transaction of type
    'payout' already exists for that payment; this project does not
    implement the settlement-initiation side of that transition, only
    the reporting view described in Section 4.5.
    """
    rows = (
        db.session.query(Driver, Ride, Payment)
        .join(Ride, Ride.driver_id == Driver.driver_id)
        .join(Payment, Payment.ride_id == Ride.ride_id)
        .filter(Payment.payment_status == "captured")
        .all()
    )

    payouts = {}
    for driver, ride, payment in rows:
        settled = Transaction.query.filter_by(
            payment_id=payment.payment_id, transaction_type="payout", status="success"
        ).first() is not None

        bucket = payouts.setdefault(driver.driver_id, {
            "driver_id": driver.driver_id,
            "driver_name": driver.full_name,
            "pending_amount": 0.0,
            "settled_amount": 0.0,
        })
        amount = float(payment.fare_amount)
        if settled:
            bucket["settled_amount"] += amount
        else:
            bucket["pending_amount"] += amount

    return jsonify(list(payouts.values())), 200


@admin_bp.get("/support-tickets")
@roles_required("admin")
def list_support_tickets():
    status_filter = request.args.get("status", "open")
    query = SupportTicket.query
    if status_filter != "all":
        query = query.filter_by(status=status_filter)
    tickets = query.order_by(SupportTicket.created_at.desc()).all()
    return jsonify([{
        "ticket_id": t.ticket_id,
        "full_name": t.full_name,
        "email": t.email,
        "reason": t.reason,
        "message": t.message,
        "status": t.status,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    } for t in tickets]), 200


@admin_bp.patch("/support-tickets/<ticket_id>")
@roles_required("admin")
def update_support_ticket(ticket_id):
    ticket = SupportTicket.query.get_or_404(ticket_id)
    data = request.get_json(silent=True) or {}
    new_status = data.get("status")
    if new_status not in {"open", "resolved"}:
        return jsonify({"detail": "status must be 'open' or 'resolved'"}), 400

    reactivate = bool(data.get("reactivate_rider"))
    reactivation_result = None
    if reactivate:
        reactivation_result = _reactivate_rider_by_email(ticket.email)

    ticket.status = new_status
    db.session.commit()

    response = {"ticket_id": ticket.ticket_id, "status": ticket.status}
    if reactivation_result is not None:
        response["reactivation"] = reactivation_result
    return jsonify(response), 200


def _reactivate_rider_by_email(email: str) -> dict:
    """
    What "reactivate if necessary" does: finds the rider by the email
    on the ticket, lifts the suspension, and emails them that they can
    log in again. If no matching rider exists or they weren't
    suspended, says so instead of pretending it worked.
    """
    rider = User.query.filter_by(email=email).first()
    if rider is None:
        return {"found": False, "was_suspended": False}
    if not rider.is_suspended:
        return {"found": True, "was_suspended": False}

    rider.is_suspended = False
    rider.suspended_at = None
    rider.suspended_reason = None
    db.session.commit()

    email_log = send_email(
        to_email=rider.email,
        subject="Your RHPTPS account has been reactivated",
        body=(
            f"Hi {rider.full_name},\n\n"
            "Following a review, your account has been reactivated. You "
            "can log in and book rides again.\n\n"
            "— RHPTPS Trust & Safety"
        ),
    )
    return {"found": True, "was_suspended": True, "reactivated": True, "email_status": email_log.status}
