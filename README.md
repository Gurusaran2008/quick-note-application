# Quick Notes

A modern single-page note-taking app. Write, edit, search and delete notes in a polished blue-and-white dashboard, with every change saved to a SQLite database through a Flask REST API.

## Overview

Quick Notes shows how a browser frontend, a Python backend and a database work together:

1. The browser sends an HTTP request with `fetch()` (for example, "save this note").
2. Flask validates the request and runs a parameterized SQL query.
3. SQLite stores the data permanently in `notes.db`.
4. Flask answers with JSON and the page updates instantly, without a refresh.

## Features

- Create notes with an optional title and a required body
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

Flask is the only third-party dependency.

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

The SQLite database file `notes.db` and its `notes` table are created automatically on first start. To use a different database location, set the `QUICKNOTES_DB` environment variable.

## API Documentation

Base URL: `http://127.0.0.1:5000`. All request and response bodies are JSON.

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

### Limits

Title: 100 characters. Note content: 5000 characters. Unexpected server or database errors return `500` with a JSON `error` message.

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
- **Backend** exposes four REST endpoints and validates every payload before touching the database.
- **Database** holds one `notes` table (`id`, `title`, `content`, `created_at`, `updated_at`).

## Screenshots

Add your own screenshots to a `screenshots/` folder and reference them here:

<!--
![Dashboard](screenshots/dashboard.png)
![Edit dialog](screenshots/edit-dialog.png)
![Empty state](screenshots/empty-state.png)
![Mobile view](screenshots/mobile.png)
-->

## Testing Checklist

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
