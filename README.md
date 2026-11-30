# Quick Notes

A modern single-page note-taking app with account registration, login and logout. Each user can write, edit, search and delete only their own notes in a polished blue-and-white dashboard. Flask stores accounts and notes in SQLite and exposes a REST API.

## Overview

Quick Notes shows how a browser frontend, a Python backend and a database work together:

1. The browser sends an HTTP request with `fetch()` (for example, "save this note").
2. Flask validates the request and runs a parameterized SQL query.
3. SQLite stores the data permanently in `notes.db`.
4. Flask answers with JSON and the page updates instantly, without a refresh.
5. Passwords are stored as secure hashes, and signed-in users can access only their own notes.

## Features

- Create notes with an optional title and a required body
- Create an account, log in, and log out
- Keep notes private to their owner
- Welcoming sign-in homepage and responsive notes dashboard
- All notes load from SQLite and survive browser refreshes and server restarts
- Edit notes in a dialog; edited notes show an "Edited" timestamp
- Delete notes with a confirmation dialog
- Creation date and time on every note (shown in the visitor's local time zone)
- Live total count of saved notes, plus a matching count while searching
- Debounced search across titles and content, with highlighted matches
- Validation on both client and server (empty, whitespace-only and oversized notes are rejected)
- Success and error toast notifications
- Friendly empty states (no notes yet, no search results) and loading placeholders
- Responsive layout for desktop, tablet and mobile
- Keyboard friendly: visible focus, `Ctrl/Cmd + Enter` saves, `Esc` closes dialogs
- Secure by design: parameterized SQL only, and note text is rendered with `textContent` (no unsafe HTML)

## Technology Stack

| Layer    | Technology                           |
|----------|--------------------------------------|
| Frontend | HTML5, CSS3, JavaScript (ES6)        |
| Backend  | Python 3.9+, Flask, REST API         |
| Database | SQLite (Python standard library)     |

Flask is the application dependency; Gunicorn is included as a production WSGI server.

## Installation

```bash
# 1. Get the project
git clone https://github.com/<your-username>/quick-note-application.git
cd quick-note-application

# 2. Create and activate a virtual environment
python -m venv venv
source venv/bin/activate          # macOS / Linux
venv\Scripts\activate             # Windows (PowerShell or CMD)

# 3. Install dependencies
pip install -r requirements.txt
```

## Running the Application

```bash
python app.py
```

Open **http://127.0.0.1:5000** in your browser.

The SQLite database file `notes.db`, its `users` table, and its `notes` table are created automatically on first start. To use a different database location, set the `QUICKNOTES_DB` environment variable.

For deployments, set a persistent, random `QUICKNOTES_SECRET_KEY` so sessions remain valid across restarts and Gunicorn workers. Set `QUICKNOTES_COOKIE_SECURE=true` when serving over HTTPS. Without a configured secret, the app generates a temporary key at startup, which signs users out when the process restarts.

```bash
# Example production start command (configure the environment variables first)
gunicorn app:app
```

## API Documentation

Base URL: `http://127.0.0.1:5000`. All request and response bodies are JSON.

### Authentication

Accounts use a unique username (3-32 letters, numbers, or underscores) or a valid email address, and a password of exactly 8 characters when registering. Usernames and email addresses are case-insensitive. Passwords are stored as hashes, not plaintext. Successful registration and login set an HttpOnly, SameSite=Lax session cookie. Login continues to accept passwords up to 128 characters so existing accounts with longer passwords remain usable.

| Endpoint | Request | Success | Other responses |
|----------|---------|---------|-----------------|
| `POST /api/auth/register` | `{"username":"alice or alice@example.com","password":"8 characters"}` | `201 Created`, returns the signed-in user | `400 Bad Request` for invalid input; `409 Conflict` if the username or email is taken |
| `POST /api/auth/login` | `{"username":"alice or alice@example.com","password":"..."}` | `200 OK`, returns the signed-in user | `400 Bad Request` for invalid input; `401 Unauthorized` for incorrect credentials |
| `GET /api/auth/me` | — | `200 OK`, returns the signed-in user | `401 Unauthorized` if signed out |
| `POST /api/auth/logout` | — | `200 OK`, clears the session | — |

All `/api/notes` endpoints require a signed-in session. Each list, create, update and delete operation is scoped to the current user; trying to access another user's note returns `404 Not Found`.

### Note object

```json
{
  "id": 1,
  "title": "Team meeting",
  "content": "Discuss roadmap.",
  "created_at": "2026-11-30T04:15:02+00:00",
  "updated_at": "2026-11-30T04:15:02+00:00"
}
```

Timestamps are stored in UTC (ISO 8601).

### `GET /api/notes`

Returns all notes, newest first. Optional query parameter `q` searches titles and content (case-insensitive).

`200 OK`
```json
{ "notes": [ { "...": "note object" } ], "count": 1, "total": 3 }
```
`count` is the number of notes returned; `total` is the number of notes in the database.

### `POST /api/notes`

Create a note.

```json
{ "title": "Optional title", "content": "Required text" }
```

| Status | Meaning |
|--------|---------|
| `201 Created` | Returns the new note object |
| `400 Bad Request` | Empty content, wrong types, or text too long. Body: `{"error": "..."}` |

### `PUT /api/notes/<id>`

Update a note. Same body and validation as `POST`.

| Status | Meaning |
|--------|---------|
| `200 OK` | Returns the updated note |
| `400 Bad Request` | Validation failed |
| `404 Not Found` | No note with this id |

### `DELETE /api/notes/<id>`

| Status | Meaning |
|--------|---------|
| `200 OK` | `{"message": "Note deleted.", "id": 1}` |
| `404 Not Found` | No note with this id |

### Limits and existing databases

Title: 100 characters. Note content: 5000 characters. Unexpected server or database errors return `500` with a JSON `error` message. On an existing database, startup adds an owner column to the notes table. Existing notes remain in the database but are unassigned and hidden from user accounts; assign them with a one-time database migration if they should belong to a particular user.

### Example with curl

```bash
curl -X POST http://127.0.0.1:5000/api/notes \
     -H "Content-Type: application/json" \
     -d '{"title":"Hello","content":"My first note"}'

curl "http://127.0.0.1:5000/api/notes?q=hello"
```

## Project Structure

```
quick-note-application/
├── app.py              # Flask app, SQLite access layer, validation, REST API
├── requirements.txt    # Python dependencies
├── README.md           # This file
├── .gitignore          # Excludes venv, caches and notes.db
├── templates/
│   └── index.html      # Single-page UI markup
└── static/
    ├── style.css       # Design tokens, layout, components, responsive rules
    └── script.js       # fetch() calls, rendering, search, dialogs, toasts
└── tests/
    └── test_auth.py    # Authentication, migration and note privacy tests
```

`notes.db` appears after the first run and is ignored by Git.

## Architecture

```
Browser (HTML / CSS / JS)
        │  fetch(): JSON request
        ▼
Flask (app.py): routes, validation, error handling
        │  parameterized SQL
        ▼
SQLite (notes.db): permanent storage
```

- **Frontend** keeps a list of notes in memory and re-renders after each successful API call.
- **Backend** validates authentication and note payloads before database operations.
- **Database** holds `users` and `notes` tables; each owned note references its user.

## Screenshots

Add your own screenshots to a `screenshots/` folder and reference them here:

<!--
![Dashboard](screenshots/dashboard.png)
![Edit dialog](screenshots/edit-dialog.png)
![Empty state](screenshots/empty-state.png)
![Mobile view](screenshots/mobile.png)
-->

## Testing Checklist

- [ ] Register an account: username and password are validated, and the account is signed in
- [ ] Log out and log back in: the dashboard is protected while signed out
- [ ] Create two accounts: each account sees and manages only its own notes
- [ ] Try to edit or delete another account's note: the API returns `404`
- [ ] Save a new note: success toast appears and the note shows without a reload
- [ ] Save several notes: newest appears first and the saved count increases
- [ ] Refresh the page: all notes are still there
- [ ] Edit a note: changes persist and an "Edited" time appears
- [ ] Delete a note: confirmation appears, and cancel keeps the note
- [ ] Confirm a delete: the note disappears and the count decreases
- [ ] Search: results filter live, matches are highlighted, and the total stays correct
- [ ] Submit an empty or whitespace-only note: an error is shown and nothing is saved
- [ ] Resize the browser (or use device mode): layout adapts from desktop to mobile
- [ ] Inspect the database: `sqlite3 notes.db "SELECT * FROM notes;"` matches the UI
- [ ] Run the authentication suite: `python -m unittest discover -s tests -v`

## Publishing to GitHub

```bash
git init
git add .
git commit -m "Initial commit: Quick Notes application"
git branch -M main
git remote add origin https://github.com/<your-username>/quick-note-application.git
git push -u origin main
```

Create the empty repository on github.com first (no README or .gitignore), then copy its URL into the `remote add` command.

## License

Created as an internship project. Free to use and modify for learning purposes.
