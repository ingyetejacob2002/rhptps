"""
Real payment gateway integration (Paystack) — this is what makes card
and wallet payments a genuine payment-transaction-processing flow
rather than a coin-flip simulation.

Why the redirect flow, not a "charge card" form on our own site: PCI-
DSS compliance means an application should never collect or touch raw
card numbers on its own server unless it is itself a certified
payment processor. The correct, standard integration pattern — and
what every real Paystack integration does — is:

    1. We POST to /transaction/initialize with the amount and the
       rider's email; Paystack hands back a one-time checkout URL.
    2. The browser is redirected to that URL. The rider enters their
       card details on PAYSTACK'S page, not ours.
    3. Paystack redirects the browser back to our callback route with
       a `reference`.
    4. We GET /transaction/verify/<reference> — server-to-server, using
       our secret key — and trust *that* response, not anything the
       browser tells us, to decide whether the payment succeeded.

This module only activates when PAYSTACK_SECRET_KEY is configured
(see app/config.py); otherwise app/payments/routes.py falls back to
the simulated sandbox gateway, so the app and its test suite work
identically with zero external credentials.

Paystack's test-mode keys (free, from https://dashboard.paystack.com)
never move real money — test-mode transactions are simulated on
Paystack's side using published test cards.
"""
import requests
from flask import current_app


class PaystackError(Exception):
    """Raised when Paystack's API is unreachable or returns an error."""


def is_configured() -> bool:
    return bool(current_app.config.get("PAYSTACK_SECRET_KEY"))


def _headers():
    return {
        "Authorization": f"Bearer {current_app.config['PAYSTACK_SECRET_KEY']}",
        "Content-Type": "application/json",
    }


def initialize_transaction(email: str, amount_naira: float, reference: str, callback_url: str) -> dict:
    """
    Starts a Paystack transaction. Returns {"authorization_url", "access_code", "reference"}.
    Amount is converted to kobo (Paystack's smallest currency unit)
    since the API rejects fractional Naira amounts.
    """
    base_url = current_app.config["PAYSTACK_BASE_URL"]
    payload = {
        "email": email,
        "amount": int(round(amount_naira * 100)),
        "reference": reference,
        "callback_url": callback_url,
        "currency": "NGN",
    }
    try:
        resp = requests.post(
            f"{base_url}/transaction/initialize",
            json=payload, headers=_headers(), timeout=15,
        )
        body = resp.json()
    except (requests.RequestException, ValueError) as exc:
        raise PaystackError(f"Could not reach Paystack: {exc}") from exc

    if not resp.ok or not body.get("status"):
        raise PaystackError(body.get("message", "Paystack initialize failed"))

    data = body["data"]
    return {
        "authorization_url": data["authorization_url"],
        "access_code": data["access_code"],
        "reference": data["reference"],
    }


def verify_transaction(reference: str) -> dict:
    """
    Confirms a transaction's real outcome directly with Paystack (never
    trust a client-supplied "it worked"). Returns
    {"status": "success"|"failed"|"abandoned"|..., "amount_naira": float, "gateway_response": str}.
    """
    base_url = current_app.config["PAYSTACK_BASE_URL"]
    try:
        resp = requests.get(
            f"{base_url}/transaction/verify/{reference}",
            headers=_headers(), timeout=15,
        )
        body = resp.json()
    except (requests.RequestException, ValueError) as exc:
        raise PaystackError(f"Could not reach Paystack: {exc}") from exc

    if not resp.ok or not body.get("status"):
        raise PaystackError(body.get("message", "Paystack verify failed"))

    data = body["data"]
    return {
        "status": data.get("status", "failed"),
        "amount_naira": (data.get("amount") or 0) / 100,
        "gateway_response": data.get("gateway_response", ""),
        "reference": data.get("reference", reference),
    }
