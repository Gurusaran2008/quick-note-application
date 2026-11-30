"""
Quick Note Application - Flask backend.

Responsibilities
----------------
* Serve the single-page frontend (templates/index.html + static assets).
* Expose a REST API for notes (GET / POST / PUT / DELETE).
* Persist notes in a SQLite database using parameterized queries only.

Run with:  python app.py
"""

import logging
import os
import re
import secrets
import sqlite3
from datetime import datetime, timezone
from functools import wraps

from flask import Flask, g, jsonify, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE = os.environ.get("QUICKNOTES_DB", os.path.join(BASE_DIR, "notes.db"))

TITLE_MAX_LENGTH = 100
CONTENT_MAX_LENGTH = 5000
USERNAME_PATTERN = re.compile(r"^[a-z0-9_]{3,32}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USERNAME_MAX_LENGTH = 254
PASSWORD_LENGTH = 8
PASSWORD_MAX_LENGTH = 128

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False
app.secret_key = os.environ.get("QUICKNOTES_SECRET_KEY") or secrets.token_hex(32)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get(
    "QUICKNOTES_COOKIE_SECURE", ""
).lower() in {"1", "true", "yes"}
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("quick-notes")


# --------------------------------------------------------------------------- #
# Database layer
# --------------------------------------------------------------------------- #
def get_db():
    """Return a per-request SQLite connection (created lazily)."""
    if "db" not in g:
        g.db = sqlite3.connect(app.config.get("DATABASE", DATABASE))
        g.db.row_factory = sqlite3.Row  # rows behave like dicts
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exception=None):
    """Close the connection at the end of every request."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(path=None):
    """Create or migrate the users and notes tables."""
    conn = sqlite3.connect(path or app.config.get("DATABASE", DATABASE))
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                username      TEXT    NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT    NOT NULL,
                created_at    TEXT    NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notes (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title      TEXT    NOT NULL DEFAULT '',
                content    TEXT    NOT NULL,
                created_at TEXT    NOT NULL,
                updated_at TEXT    NOT NULL
            )
            """
        )
        columns = {
            row[1] for row in conn.execute("PRAGMA table_info(notes)").fetchall()
        }
        if "owner_id" not in columns:
            conn.execute(
                "ALTER TABLE notes ADD COLUMN owner_id INTEGER REFERENCES users(id)"
            )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_notes_owner_id ON notes(owner_id)"
        )
        conn.commit()
    finally:
        conn.close()


def now_iso():
    """Current UTC time as an ISO-8601 string (the browser localises it)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def row_to_dict(row):
    return {
        "id": row["id"],
        "title": row["title"],
        "content": row["content"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def escape_like(term):
    """Escape LIKE wildcards so user input is matched literally."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
def validate_note_payload(payload):
    """
    Validate and normalise a JSON payload.
    Returns (clean_data, error_message). Exactly one of them is None.
    """
    if not isinstance(payload, dict):
        return None, "Request body must be a JSON object."

    title = payload.get("title", "")
    content = payload.get("content", "")

    if title is None:
        title = ""
    if not isinstance(title, str) or not isinstance(content, str):
        return None, "Title and content must be text."

    title, content = title.strip(), content.strip()

    if not content:
        return None, "Note content cannot be empty."
    if len(title) > TITLE_MAX_LENGTH:
        return None, f"Title must be {TITLE_MAX_LENGTH} characters or fewer."
    if len(content) > CONTENT_MAX_LENGTH:
        return None, f"Note must be {CONTENT_MAX_LENGTH} characters or fewer."

    return {"title": title, "content": content}, None


def error_response(message, status):
    return jsonify({"error": message}), status


def validate_auth_payload(payload, registration=False):
    """Validate and normalise a username/password JSON payload."""
    if not isinstance(payload, dict):
        return None, "Request body must be a JSON object."

    username = payload.get("username")
    password = payload.get("password")
    if not isinstance(username, str) or not isinstance(password, str):
        return None, "Username and password must be text."

    username = username.strip().lower()
    is_username = USERNAME_PATTERN.fullmatch(username) is not None
    is_email = (
        len(username) <= USERNAME_MAX_LENGTH
        and EMAIL_PATTERN.fullmatch(username) is not None
    )
    if registration and not (is_username or is_email):
        return None, "Enter a 3-32 character username or a valid email address."
    if not registration and (not username or len(username) > USERNAME_MAX_LENGTH):
        return None, f"Username or email must be 1-{USERNAME_MAX_LENGTH} characters."
    if not password or len(password) > PASSWORD_MAX_LENGTH:
        return None, f"Password must be 1-{PASSWORD_MAX_LENGTH} characters."
    if registration and len(password) != PASSWORD_LENGTH:
        return None, f"Password must be exactly {PASSWORD_LENGTH} characters."

    return {"username": username, "password": password}, None


def current_user():
    """Return the signed-in user, clearing stale sessions."""
    user_id = session.get("user_id")
    if not isinstance(user_id, int):
        return None

    user = get_db().execute(
        "SELECT id, username FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if user is None:
        session.clear()
    return user


def login_required(view):
    """Require a valid user session for a notes API route."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            return error_response("Please log in to access your notes.", 401)
        return view(*args, **kwargs)

    return wrapped


# --------------------------------------------------------------------------- #
# Page route
# --------------------------------------------------------------------------- #
@app.route("/")
def index():
    return render_template(
        "index.html",
        title_max=TITLE_MAX_LENGTH,
        content_max=CONTENT_MAX_LENGTH,
    )


# --------------------------------------------------------------------------- #
# Authentication API
# --------------------------------------------------------------------------- #
@app.route("/api/auth/register", methods=["POST"])
def register():
    """Create an account and sign the new user in."""
    data, error = validate_auth_payload(request.get_json(silent=True), registration=True)
    if error:
        return error_response(error, 400)

    db = get_db()
    cursor = db.execute(
        """
        INSERT INTO users (username, password_hash, created_at)
        VALUES (?, ?, ?)
        ON CONFLICT(username) DO NOTHING
        """,
        (data["username"], generate_password_hash(data["password"]), now_iso()),
    )
    if cursor.rowcount == 0:
        return error_response("That username is already taken.", 409)
    db.commit()

    session.clear()
    session["user_id"] = cursor.lastrowid
    return jsonify({"user": {"username": data["username"]}}), 201


@app.route("/api/auth/login", methods=["POST"])
def login():
    """Verify credentials and start a fresh user session."""
    data, error = validate_auth_payload(request.get_json(silent=True))
    if error:
        return error_response(error, 400)

    user = get_db().execute(
        "SELECT id, username, password_hash FROM users WHERE username = ?",
        (data["username"],),
    ).fetchone()
    if user is None or not check_password_hash(user["password_hash"], data["password"]):
        return error_response("Invalid username or password.", 401)

    session.clear()
    session["user_id"] = user["id"]
    return jsonify({"user": {"username": user["username"]}})


@app.route("/api/auth/logout", methods=["POST"])
def logout():
    """End the current session."""
    session.clear()
    return jsonify({"message": "Logged out."})


@app.route("/api/auth/me", methods=["GET"])
def auth_me():
    """Return the signed-in user or 401."""
    user = current_user()
    if user is None:
        return error_response("Please log in.", 401)
    return jsonify({"user": {"username": user["username"]}})


# --------------------------------------------------------------------------- #
# REST API
# --------------------------------------------------------------------------- #
@app.route("/api/notes", methods=["GET"])
@login_required
def list_notes():
    """Return all notes, newest first. Optional ?q= filters title/content."""
    query = request.args.get("q", "").strip()
    db = get_db()
    user_id = session["user_id"]

    total = db.execute(
        "SELECT COUNT(*) FROM notes WHERE owner_id = ?", (user_id,)
    ).fetchone()[0]

    if query:
        pattern = f"%{escape_like(query)}%"
        rows = db.execute(
            """
            SELECT * FROM notes
            WHERE owner_id = ?
              AND (title LIKE ? ESCAPE '\\' OR content LIKE ? ESCAPE '\\')
            ORDER BY datetime(created_at) DESC, id DESC
            """,
            (user_id, pattern, pattern),
        ).fetchall()
    else:
        rows = db.execute(
            """
            SELECT * FROM notes WHERE owner_id = ?
            ORDER BY datetime(created_at) DESC, id DESC
            """,
            (user_id,),
        ).fetchall()

    return jsonify(
        {"notes": [row_to_dict(r) for r in rows], "count": len(rows), "total": total}
    )


@app.route("/api/notes", methods=["POST"])
@login_required
def create_note():
    """Create a note. Body: {"title": "optional", "content": "required"}."""
    data, error = validate_note_payload(request.get_json(silent=True))
    if error:
        return error_response(error, 400)

    timestamp = now_iso()
    db = get_db()
    cursor = db.execute(
        """
        INSERT INTO notes (owner_id, title, content, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (session["user_id"], data["title"], data["content"], timestamp, timestamp),
    )
    db.commit()

    row = db.execute("SELECT * FROM notes WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return jsonify(row_to_dict(row)), 201


@app.route("/api/notes/<int:note_id>", methods=["PUT"])
@login_required
def update_note(note_id):
    """Update title/content of an existing note."""
    data, error = validate_note_payload(request.get_json(silent=True))
    if error:
        return error_response(error, 400)

    db = get_db()
    cursor = db.execute(
        """
        UPDATE notes SET title = ?, content = ?, updated_at = ?
        WHERE id = ? AND owner_id = ?
        """,
        (data["title"], data["content"], now_iso(), note_id, session["user_id"]),
    )
    db.commit()

    if cursor.rowcount == 0:
        return error_response("Note not found.", 404)

    row = db.execute(
        "SELECT * FROM notes WHERE id = ? AND owner_id = ?",
        (note_id, session["user_id"]),
    ).fetchone()
    return jsonify(row_to_dict(row)), 200


@app.route("/api/notes/<int:note_id>", methods=["DELETE"])
@login_required
def delete_note(note_id):
    """Delete a note by id."""
    db = get_db()
    cursor = db.execute(
        "DELETE FROM notes WHERE id = ? AND owner_id = ?",
        (note_id, session["user_id"]),
    )
    db.commit()

    if cursor.rowcount == 0:
        return error_response("Note not found.", 404)
    return jsonify({"message": "Note deleted.", "id": note_id}), 200


# --------------------------------------------------------------------------- #
# Error handlers (always answer the API with JSON, never HTML)
# --------------------------------------------------------------------------- #
@app.errorhandler(404)
def handle_404(_error):
    if request.path.startswith("/api/"):
        return error_response("Resource not found.", 404)
    return "Page not found.", 404


@app.errorhandler(405)
def handle_405(_error):
    return error_response("Method not allowed.", 405)


@app.errorhandler(sqlite3.Error)
def handle_db_error(error):
    logger.exception("Database error: %s", error)
    return error_response("A database error occurred. Please try again.", 500)


@app.errorhandler(Exception)
def handle_unexpected(error):
    # Let Flask render its own HTTP errors (404, 405, ...) untouched.
    from werkzeug.exceptions import HTTPException

    if isinstance(error, HTTPException):
        return error
    logger.exception("Unexpected error: %s", error)
    return error_response("Something went wrong on the server.", 500)


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
init_db()  # also runs when imported (tests, WSGI servers)

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
