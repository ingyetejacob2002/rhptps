"""
Configuration for the RHPTPS backend.

Chapter 3 / Chapter 4 of the project specify PostgreSQL as the
production database (transactional integrity, FOR UPDATE row locking).
For a zero-setup local demo this defaults to SQLite, but every model,
constraint and query is written in standard SQLAlchemy so switching to
Postgres is just a matter of setting DATABASE_URL — see README.md.
"""
import os
from datetime import timedelta


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-in-production")

    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "sqlite:///rhptps.db"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "dev-jwt-secret-change-in-production")
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=15)
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(days=7)

    # Fraud detection (Section 4.3.4)
    FRAUD_RISK_THRESHOLD = 70
    FRAUD_VELOCITY_WINDOW_MINUTES = 2
    FRAUD_VELOCITY_TRIP_COUNT = 2

    # Fare computation (Section 4.3.2)
    BASE_FARE = 200.00
    RATE_PER_KM = 90.00
    RATE_PER_MINUTE = 15.00

    # Simulated sandbox payment gateway (Section 3.15 / 4.2)
    GATEWAY_SIMULATED_FAILURE_RATE = float(os.environ.get("GATEWAY_SIMULATED_FAILURE_RATE", "0.0"))
    GATEWAY_LATENCY_SECONDS = float(os.environ.get("GATEWAY_LATENCY_SECONDS", "0.0"))

    # Email (confirmed-fraud rider notice). Left unset, the app "sends"
    # email by logging it to the EmailLog table instead of a real SMTP
    # call — see app/email.py. Set MAIL_SERVER (and friends) via
    # environment variables to send for real.
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", "587"))
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD", "")
    MAIL_USE_TLS = os.environ.get("MAIL_USE_TLS", "true").lower() == "true"
    MAIL_DEFAULT_SENDER = os.environ.get("MAIL_DEFAULT_SENDER", "support@rhptps.example")
    SUPPORT_EMAIL = os.environ.get("SUPPORT_EMAIL", "support@rhptps.example")

    # Real payment gateway (Paystack). Left unset, card/wallet payments
    # fall back to the simulated sandbox gateway in app/gateway.py — the
    # same "real if configured, simulated otherwise" pattern as email.
    # Get free TEST-mode keys from https://dashboard.paystack.com after
    # signing up — test mode never moves real money.
    PAYSTACK_SECRET_KEY = os.environ.get("PAYSTACK_SECRET_KEY", "")
    PAYSTACK_PUBLIC_KEY = os.environ.get("PAYSTACK_PUBLIC_KEY", "")
    PAYSTACK_BASE_URL = os.environ.get("PAYSTACK_BASE_URL", "https://api.paystack.co")


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=15)
