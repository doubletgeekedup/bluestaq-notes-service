"""Pagination parsing and the list response envelope.

Every list endpoint uses these two functions so pagination behaves
identically everywhere: default 20, hard cap 100, and total counts
only what the caller is allowed to see.
"""
from flask import jsonify, request

from . import config


def pagination():
    """Return (limit, offset, error)."""
    try:
        limit = int(request.args.get("limit", config.DEFAULT_LIMIT))
        offset = int(request.args.get("offset", 0))
    except ValueError:
        return None, None, "limit and offset must be integers"
    if limit < 1 or offset < 0:
        return None, None, "limit must be >= 1 and offset >= 0"
    return min(limit, config.MAX_LIMIT), offset, None


def page(key, items, total, limit, offset):
    return jsonify({key: items, "total": total, "limit": limit,
                    "offset": offset})
