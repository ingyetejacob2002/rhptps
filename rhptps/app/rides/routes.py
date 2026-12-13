"""
Rides module.

Endpoints (Section 4.5):
    POST /api/rides              - Rider  - create a ride + open its Payment record
    GET  /api/rides/<id>/fare    - Rider, Driver - retrieve the computed fare
"""
from flask import Blueprint, jsonify, request

from app.extensions import db
from app.models import Ride, Payment, Driver, User
from app.fare import compute_fare
from app.security import roles_required, current_identity
from app.virtual_account import generate_virtual_account

rides_bp = Blueprint("rides", __name__, url_prefix="/api/rides")


@rides_bp.post("")
@roles_required("rider")
def create_ride():
    data = request.get_json(silent=True) or {}
    user_id, _role = current_identity()

    rider = User.query.get(user_id)
    if rider and rider.is_suspended:
        return jsonify({
            "detail": "Your account has been suspended. Please contact support for help."
        }), 403

    required = ["driver_id", "distance_km", "duration_minutes"]
    missing = [f for f in required if data.get(f) in (None, "")]
    if missing:
        return jsonify({"detail": "Validation failed", "missing": missing}), 400

    if not Driver.query.get(data["driver_id"]):
        return jsonify({"detail": "driver_id does not reference a known driver"}), 404

    ride = Ride(
        user_id=user_id,
        driver_id=data["driver_id"],
        pickup_location=data.get("pickup_location", ""),
        dropoff_location=data.get("dropoff_location", ""),
        distance_km=data["distance_km"],
        duration_minutes=data["duration_minutes"],
        ride_status="completed",
    )
    db.session.add(ride)
    db.session.flush()  # assigns ride.ride_id

    fare = compute_fare(
        distance_km=float(data["distance_km"]),
        duration_minutes=int(data["duration_minutes"]),
        surge_multiplier=float(data.get("surge_multiplier", 1.0)),
        promo_discount=float(data.get("promo_discount", 0.0)),
    )

    payment = Payment(
        ride_id=ride.ride_id,
        fare_amount=fare,
        payment_method=data.get("payment_method", "card"),
        payment_status="pending",
    )

    if payment.payment_method == "transfer":
        va = generate_virtual_account(rider.full_name if rider else "Rider")
        payment.virtual_account_number = va["account_number"]
        payment.virtual_account_bank = va["bank"]
        payment.virtual_account_name = va["account_name"]

    db.session.add(payment)
    db.session.commit()

    response = {
        "ride_id": ride.ride_id,
        "payment_id": payment.payment_id,
        "fare_amount": str(payment.fare_amount),
        "payment_method": payment.payment_method,
        "ride_status": ride.ride_status,
    }
    if payment.payment_method == "transfer":
        response["virtual_account"] = {
            "bank": payment.virtual_account_bank,
            "account_number": payment.virtual_account_number,
            "account_name": payment.virtual_account_name,
        }
    return jsonify(response), 201


@rides_bp.get("/<ride_id>/fare")
@roles_required("rider", "driver")
def get_fare(ride_id):
    ride = Ride.query.get_or_404(ride_id)
    if not ride.payment:
        return jsonify({"detail": "No payment record for this ride yet"}), 404
    return jsonify({
        "ride_id": ride.ride_id,
        "distance_km": str(ride.distance_km),
        "duration_minutes": ride.duration_minutes,
        "fare_amount": str(ride.payment.fare_amount),
    }), 200


# A separate blueprint at /api/drivers, not /api/rides, but defined
# here since it exists purely to support ride creation: without it a
# rider has no way to discover a driver_id to book, short of a driver
# reading their UUID out loud (Section 3.7's "driver selection" step,
# simplified — this project does not implement live matching/dispatch).
drivers_bp = Blueprint("drivers", __name__, url_prefix="/api/drivers")


@drivers_bp.get("")
@roles_required("rider")
def list_drivers():
    drivers = Driver.query.order_by(Driver.full_name).limit(100).all()
    return jsonify([{
        "driver_id": d.driver_id,
        "full_name": d.full_name,
        "vehicle_reg_number": d.vehicle_reg_number,
        "rating": str(d.rating) if d.rating is not None else None,
    } for d in drivers]), 200
