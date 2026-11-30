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
import sqlite3
from datetime import datetime, timezone

from flask import Flask, g, jsonify, render_template, request

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE = os.environ.get("QUICKNOTES_DB", os.path.join(BASE_DIR, "notes.db"))

TITLE_MAX_LENGTH = 100
CONTENT_MAX_LENGTH = 5000

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False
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
    return g.db


@app.teardown_appcontext
def close_db(_exception=None):
    """Close the connection at the end of every request."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(path=None):
    """Create the notes table if it does not exist yet."""
    conn = sqlite3.connect(path or app.config.get("DATABASE", DATABASE))
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notes (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                title      TEXT    NOT NULL DEFAULT '',
                content    TEXT    NOT NULL,
                created_at TEXT    NOT NULL,
                updated_at TEXT    NOT NULL
            )
            """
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
# REST API
# --------------------------------------------------------------------------- #
@app.route("/api/notes", methods=["GET"])
def list_notes():
    """Return all notes, newest first. Optional ?q= filters title/content."""
    query = request.args.get("q", "").strip()
    db = get_db()

    total = db.execute("SELECT COUNT(*) FROM notes").fetchone()[0]

    if query:
        pattern = f"%{escape_like(query)}%"
        rows = db.execute(
            """
            SELECT * FROM notes
            WHERE title LIKE ? ESCAPE '\\' OR content LIKE ? ESCAPE '\\'
            ORDER BY datetime(created_at) DESC, id DESC
            """,
            (pattern, pattern),
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT * FROM notes ORDER BY datetime(created_at) DESC, id DESC"
        ).fetchall()

    return jsonify(
        {"notes": [row_to_dict(r) for r in rows], "count": len(rows), "total": total}
    )


@app.route("/api/notes", methods=["POST"])
def create_note():
    """Create a note. Body: {"title": "optional", "content": "required"}."""
    data, error = validate_note_payload(request.get_json(silent=True))
    if error:
        return error_response(error, 400)

    timestamp = now_iso()
    db = get_db()
    cursor = db.execute(
        "INSERT INTO notes (title, content, created_at, updated_at) VALUES (?, ?, ?, ?)",
        (data["title"], data["content"], timestamp, timestamp),
    )
    db.commit()

    row = db.execute("SELECT * FROM notes WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return jsonify(row_to_dict(row)), 201


@app.route("/api/notes/<int:note_id>", methods=["PUT"])
def update_note(note_id):
    """Update title/content of an existing note."""
    data, error = validate_note_payload(request.get_json(silent=True))
    if error:
        return error_response(error, 400)

    db = get_db()
    cursor = db.execute(
        "UPDATE notes SET title = ?, content = ?, updated_at = ? WHERE id = ?",
        (data["title"], data["content"], now_iso(), note_id),
    )
    db.commit()

    if cursor.rowcount == 0:
        return error_response("Note not found.", 404)

    row = db.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
    return jsonify(row_to_dict(row)), 200


@app.route("/api/notes/<int:note_id>", methods=["DELETE"])
def delete_note(note_id):
    """Delete a note by id."""
    db = get_db()
    cursor = db.execute("DELETE FROM notes WHERE id = ?", (note_id,))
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
