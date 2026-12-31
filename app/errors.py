"""One place for the API's error shape: {"error": "..."} + status."""
from flask import jsonify


def err(message, status):
    return jsonify({"error": message}), status


def body():
    """Return the JSON request body if it is an object, else None."""
    from flask import request

    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None
