"""Environment-configured owner authentication for private workspace features."""
import hmac
import os
from functools import wraps

from flask import jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash


def auth_is_configured():
    return bool(os.getenv("OWNER_USERNAME", "").strip() and os.getenv("OWNER_PASSWORD_HASH", "").strip())


def owner_is_authenticated():
    expected = os.getenv("OWNER_USERNAME", "").strip()
    current = str(session.get("owner_username", ""))
    return bool(expected and current and hmac.compare_digest(current, expected))


def owner_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        # Preserve public access to the basic dashboard until the owner sets
        # credentials. Once configured, protect the dashboard and API routes.
        if not auth_is_configured() or owner_is_authenticated():
            return view(*args, **kwargs)
        if request.path.startswith("/api/"):
            return jsonify({"error": "Owner login required. Please sign in first."}), 401
        return redirect(url_for("login", next=request.path))
    return wrapped


def verify_owner_credentials(username, password):
    configured_user = os.getenv("OWNER_USERNAME", "").strip()
    password_hash = os.getenv("OWNER_PASSWORD_HASH", "").strip()
    if not configured_user or not password_hash:
        return False
    if not hmac.compare_digest(str(username or ""), configured_user):
        return False
    try:
        return check_password_hash(password_hash, str(password or ""))
    except (ValueError, TypeError):
        return False
