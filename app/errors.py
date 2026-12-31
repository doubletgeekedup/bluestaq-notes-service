"""One place for the API's error shape: {"error": "..."} + status."""
from flask import jsonify


def err(message, status):
    return jsonify({"error": message}), status


class ApiError(Exception):
    """A business-rule failure, carrying its HTTP status.

    Services raise ApiError instead of building responses: a service
    knows a rule was broken and what it means, but nothing about
    HTTP. The error handler registered in create_app turns it into
    the JSON error shape above.
    """

    def __init__(self, message, status):
        super().__init__(message)
        self.message = message
        self.status = status


def body():
    """Return the JSON request body if it is an object, else None."""
    from flask import request

    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None
