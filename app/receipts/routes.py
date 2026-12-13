"""
Transaction logging / receipt module (Section 4.3.5). A structured
digital receipt is generated the moment a capture succeeds; this module
exposes it for retrieval as JSON (Section 4.5: GET /api/receipts/<id>).
"""
from uuid import uuid4

from flask import Blueprint, jsonify

from app.models import Transaction
from app.security import roles_required, current_identity

receipts_bp = Blueprint("receipts", __name__, url_prefix="/api/receipts")


def generate_receipt(transaction: Transaction) -> dict:
    payment = transaction.payment
    return {
        "receipt_id": str(uuid4()),
        "ride_id": payment.ride_id,
        "fare_amount": str(transaction.amount),
        "payment_method": payment.payment_method,
        "gateway": _gateway_label(payment),
        "status": transaction.status,
        "timestamp": transaction.created_at.isoformat() if transaction.created_at else None,
        "reference": transaction.idempotency_key,
    }


def _gateway_label(payment) -> str:
    """
    Human-readable label for which gateway actually processed this
    payment — useful on the receipt and in the admin transactions view
    to see, at a glance, which payments went through the real Paystack
    integration versus the sandbox fallback or the simulated
    bank-transfer flow.
    """
    if payment.payment_method == "transfer":
        return "Sandbox Bank Transfer"
    if payment.gateway_reference and payment.gateway_reference.startswith("sbx_"):
        return "Simulated Gateway"
    if payment.gateway_reference:
        return "Paystack"
    return "Pending"


@receipts_bp.get("/<transaction_id>")
@roles_required("rider")
def get_receipt(transaction_id):
    transaction = Transaction.query.get_or_404(transaction_id)
    user_id, _role = current_identity()
    if transaction.payment.ride.user_id != user_id:
        return jsonify({"detail": "Forbidden: not your transaction"}), 403
    if transaction.status != "success":
        return jsonify({"detail": "No receipt available: payment was not captured"}), 404
    return jsonify(generate_receipt(transaction)), 200
