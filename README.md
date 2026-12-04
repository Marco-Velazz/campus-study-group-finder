# Campus Study Group Finder

A web application for University of Virginia students to find classmates, organize
study groups, and coordinate study sessions. Created for CS 4750: Database Systems.

Built with Python, Flask, Jinja2, HTML, CSS, and JavaScript, with MySQL planned for
data storage.

## Status

The landing page and navigation are available. All other pages are under development.

## Run locally

Requires Python 3.10 or newer. A database is not required for the current version.

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000.
