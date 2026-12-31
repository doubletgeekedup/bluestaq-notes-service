"""Configuration values for the service.

Kept in one module so environment-specific values are never scattered
through route or repository code.
"""
import os

DB_PATH = os.environ.get("NOTES_DB", "notes.db")
DEFAULT_LIMIT = 20
MAX_LIMIT = 100
