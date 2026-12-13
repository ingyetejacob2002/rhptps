"""
Simulated dedicated virtual account, for the "transfer" payment method
(Section 4.3.3 extension). Real Nigerian payment gateways (Paystack,
Flutterwave) offer a "dedicated virtual account" product where a rider
transfers into a generated account number tied to one transaction;
this module fakes that same shape for a sandboxed project.

SAFETY: the bank name is deliberately fictional ("RHPTPS Sandbox
Bank") rather than a real Nigerian bank, and the account number is
tagged and structurally distinguishable from a real NUBAN. This is
not a real bank account and must never be presented as one — fake
bank-transfer details are a real-world scam pattern, so every place
this data reaches the UI must keep the "sandbox, no real funds" label
attached.
"""
import random
import uuid


def generate_virtual_account(account_holder_name: str) -> dict:
    # Structurally NUBAN-shaped (10 digits) but prefixed with 00 so it
    # can never collide with, or be mistaken for, a real account number.
    number = "00" + "".join(random.choices("0123456789", k=8))
    return {
        "bank": "RHPTPS Sandbox Bank",
        "account_number": number,
        "account_name": f"RHPTPS/{account_holder_name}"[:100],
        "reference": f"sbx-va-{uuid.uuid4().hex[:10]}",
    }
