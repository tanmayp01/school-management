# Campus Desk — School Management System

A lightweight FastAPI and SQLite web application for registering **Students**, **Teachers**, and **Staff**.

## Features

- Clean institutional registration interface with **Student**, **Teacher**, and **Staff** forms
- Light and dark theme toggle (persisted in `localStorage`)
- Server-side validation with inline field-level error messages and preserved form values
- Automatic duplicate roll-number prevention per class and section (`uq_students_class_section_roll`)
- SQLite database (`student.db`) automatically created and initialized on startup

## Project Structure

```text
├── school.py              # FastAPI app, SQLite schema, validation, and form routes
├── templates/
│   └── index.html         # Main HTML template
└── static/
    ├── style.css          # Light/dark theme and responsive layout styles
    ├── app.js             # Theme toggle and input formatting helpers
    └── school-logo.jpg    # School crest logo
```

## Run Locally

```bash
pip install -r requirements.txt
python -m uvicorn school:app --host 127.0.0.1 --port 8000
```

Then open http://127.0.0.1:8000 in your browser.

---

Made by **Tanmay Pandey**
