"""
Payment-processing module (Section 4.3.3) — the core of the RHPTPS.

Two gateway paths, chosen automatically per payment:

  - card / wallet, with PAYSTACK_SECRET_KEY configured: the real
    Paystack redirect flow (initialize -> hosted checkout -> callback
    -> server-to-server verify). See app/paystack_gateway.py for why
    this is the correct, PCI-safe shape rather than a "charge card"
    form on our own site.
  - everything else (no Paystack key configured, or payment_method ==
    "transfer"): the original simulated/sandbox flow below, which
    still demonstrates the idempotency + row-locking discipline this
    section documents.

Duplicate-transaction safeguard (Section 3.8.1): a client-supplied
idempotency_key is checked before any new capture attempt; the
Payment row is locked with SELECT ... FOR UPDATE for the duration of
a simulated capture so two concurrent requests for the same ride
cannot both charge the gateway (Isolation); the transaction insert and
payment status update commit together or not at all (Atomicity); and
a UNIQUE constraint on idempotency_key is the database-level backstop
if the application-level check is ever raced (Consistency). The real
gateway path gets its idempotency for free: Paystack's own
`reference` is what we use as idempotency_key, and verifying the same
reference twice just re-confirms the same outcome — it can't double
charge.

Note: SQLite (the local zero-setup default) does not honour FOR UPDATE
row locks the way PostgreSQL does — see README.md. Run against
PostgreSQL (docker-compose.yml provides one) to exercise the real
concurrency guarantee the simulated path claims.

Endpoints (Section 4.5):
    POST /api/payments/<ride_id>/capture  - Rider
    GET  /api/payments/callback           - Public (Paystack redirect target)
    GET  /api/payments/<id>/status        - Rider, Driver
    GET  /api/transactions                - Rider, Driver, Admin
"""
from flask import Blueprint, jsonify, request, redirect, url_for
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Payment, Transaction, Ride, User
from app import gateway
from app import paystack_gateway as paystack
from app.paystack_gateway import PaystackError
from app.fraud.rules import evaluate as evaluate_fraud
from app.security import roles_required, current_identity
from app.receipts.routes import _gateway_label

payments_bp = Blueprint("payments", __name__, url_prefix="/api/payments")


def process_payment(ride_id: str, idempotency_key: str):
    """
    Simulated-gateway path. Returns (transaction, http_status). Mirrors
    payments/services.py in Section 4.3.3 exactly, adapted to
    Flask-SQLAlchemy's session API.
    """
    existing = Transaction.query.filter_by(idempotency_key=idempotency_key).first()
    if existing:
        return existing, 200

    payment = Payment.query.filter_by(ride_id=ride_id).first()
    if payment is None:
        return None, 404

    try:
        # populate_existing() forces SQLAlchemy to overwrite the row it
        # already cached from the lookup above with the freshly locked
        # data. Without it, a request that waited on the lock would
        # re-read its own stale copy, see "pending", and charge again
        # (found by the concurrency tests in Chapter Four, Section 4.8.5).
        locked_payment = (
            db.session.query(Payment)
            .filter_by(payment_id=payment.payment_id)
            .populate_existing()
            .with_for_update()
            .first()
        )

        if locked_payment.payment_status == "captured":
            captured = Transaction.query.filter_by(
                payment_id=locked_payment.payment_id, transaction_type="capture", status="success"
            ).first()
            return captured, 200

        gateway_response = gateway.charge(
            amount=float(locked_payment.fare_amount),
            method=locked_payment.payment_method,
            reference=idempotency_key,
        )

        transaction = Transaction(
            payment_id=locked_payment.payment_id,
            transaction_type="capture",
            amount=locked_payment.fare_amount,
            status="success" if gateway_response.ok else "failed",
            idempotency_key=idempotency_key,
        )
        db.session.add(transaction)
        locked_payment.payment_status = "captured" if gateway_response.ok else "failed"
        locked_payment.gateway_reference = gateway_response.reference

        db.session.commit()

    except IntegrityError:
        # Either the same idempotency_key won a race, or the database's
        # one-successful-capture-per-payment index rejected a second
        # capture; in both cases return the capture that already won.
        db.session.rollback()
        winner = Transaction.query.filter_by(idempotency_key=idempotency_key).first()
        if winner is None:
            winner = Transaction.query.filter_by(
                payment_id=payment.payment_id, transaction_type="capture", status="success"
            ).first()
        return winner, 200

    if transaction.status == "success":
        evaluate_fraud(transaction.transaction_id)

    return transaction, 201 if transaction.status == "success" else 402


@payments_bp.post("/<ride_id>/capture")
@roles_required("rider")
def capture(ride_id):
    data = request.get_json(silent=True) or {}
    idempotency_key = data.get("idempotency_key")
    if not idempotency_key:
        return jsonify({"detail": "idempotency_key is required"}), 400

    ride = Ride.query.get_or_404(ride_id)
    user_id, _role = current_identity()
    if ride.user_id != user_id:
        return jsonify({"detail": "Forbidden: not your ride"}), 403

    payment = ride.payment
    if payment is None:
        return jsonify({"detail": "No payment record for this ride"}), 404

    use_real_gateway = payment.payment_method in ("card", "wallet") and paystack.is_configured()
    if use_real_gateway:
        return _initialize_real_payment(ride, payment, idempotency_key, user_id)

    transaction, status_code = process_payment(ride_id, idempotency_key)
    if transaction is None:
        return jsonify({"detail": "No payment record for this ride"}), status_code

    return jsonify({
        "transaction_id": transaction.transaction_id,
        "payment_id": transaction.payment_id,
        "status": transaction.status,
        "amount": str(transaction.amount),
        "idempotency_key": transaction.idempotency_key,
    }), status_code


def _initialize_real_payment(ride: Ride, payment: Payment, idempotency_key: str, user_id: str):
    existing = Transaction.query.filter_by(idempotency_key=idempotency_key).first()
    if existing:
        if existing.status == "success":
            return jsonify({
                "mode": "complete", "transaction_id": existing.transaction_id,
                "status": "success", "amount": str(existing.amount),
            }), 200
        if existing.status == "pending":
            return jsonify({
                "detail": "A payment for this ride is already in progress — "
                          "complete it in the Paystack tab, or refresh in a moment.",
                "mode": "pending",
            }), 409

    rider = User.query.get(user_id)
    callback_url = url_for("payments.paystack_callback", _external=True)

    try:
        result = paystack.initialize_transaction(
            email=rider.email,
            amount_naira=float(payment.fare_amount),
            reference=idempotency_key,
            callback_url=callback_url,
        )
    except PaystackError as exc:
        return jsonify({"detail": f"Could not start payment: {exc}"}), 502

    transaction = Transaction(
        payment_id=payment.payment_id,
        transaction_type="capture",
        amount=payment.fare_amount,
        status="pending",
        idempotency_key=idempotency_key,
    )
    db.session.add(transaction)
    payment.payment_status = "pending"
    payment.gateway_reference = result["reference"]
    db.session.commit()

    return jsonify({
        "mode": "redirect",
        "authorization_url": result["authorization_url"],
        "reference": result["reference"],
    }), 200


@payments_bp.get("/callback")
def paystack_callback():
    """
    Public by necessity: Paystack's browser redirect back to our app
    carries no JWT. Safety comes from never trusting the redirect
    itself — we always re-verify the reference directly with Paystack
    (server-to-server, our secret key) before touching any record, so
    a guessed/forged reference can at most trigger a harmless re-check.
    """
    reference = request.args.get("reference") or request.args.get("trxref")
    if not reference:
        return redirect("/payment-result?status=error")

    transaction = Transaction.query.filter_by(idempotency_key=reference).first()
    if transaction is None:
        return redirect("/payment-result?status=error")

    try:
        result = paystack.verify_transaction(reference)
    except PaystackError:
        return redirect(f"/payment-result?status=error&transaction_id={transaction.transaction_id}")

    success = result["status"] == "success"
    transaction.status = "success" if success else "failed"
    payment = transaction.payment
    payment.payment_status = "captured" if success else "failed"
    try:
        db.session.commit()
    except IntegrityError:
        # A different pending attempt for this ride was already
        # captured. The duplicate gateway charge would need a refund
        # through Paystack (out of scope); never record two captures.
        db.session.rollback()
        existing = Transaction.query.filter_by(
            payment_id=payment.payment_id, transaction_type="capture", status="success"
        ).first()
        return redirect(f"/payment-result?status=success&transaction_id={existing.transaction_id}")

    if success:
        evaluate_fraud(transaction.transaction_id)

    status = "success" if success else "failed"
    return redirect(f"/payment-result?status={status}&transaction_id={transaction.transaction_id}")


@payments_bp.get("/<payment_id>/status")
@roles_required("rider", "driver")
def status(payment_id):
    payment = Payment.query.get_or_404(payment_id)
    return jsonify({
        "payment_id": payment.payment_id,
        "ride_id": payment.ride_id,
        "payment_status": payment.payment_status,
        "fare_amount": str(payment.fare_amount),
        "gateway_reference": payment.gateway_reference,
    }), 200


# Separate blueprint: GET /api/transactions lives outside the /api/payments
# prefix per the API table in Section 4.5.
transactions_bp = Blueprint("transactions", __name__, url_prefix="/api/transactions")


@transactions_bp.get("")
@roles_required("rider", "driver", "admin")
def list_transactions():
    user_id, role = current_identity()
    query = Transaction.query.join(Payment).join(Ride)

    if role == "rider":
        query = query.filter(Ride.user_id == user_id)
    elif role == "driver":
        query = query.filter(Ride.driver_id == user_id)

    status_filter = request.args.get("status")
    if status_filter:
        query = query.filter(Transaction.status == status_filter)

    results = query.order_by(Transaction.created_at.desc()).limit(200).all()
    return jsonify([{
        "transaction_id": t.transaction_id,
        "payment_id": t.payment_id,
        "transaction_type": t.transaction_type,
        "amount": str(t.amount),
        "status": t.status,
        "payment_method": t.payment.payment_method if t.payment else None,
        "gateway": _gateway_label(t.payment) if t.payment else None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    } for t in results]), 200


@payments_bp.get("/status/<transaction_id>")
@roles_required("rider", "driver")
def transaction_status(transaction_id):
    """Lightweight poll target for the ride screen while a redirect-flow payment is pending."""
    txn = Transaction.query.get_or_404(transaction_id)
    return jsonify({"transaction_id": txn.transaction_id, "status": txn.status}), 200
