# Campus Study Group Finder

A web application for University of Virginia students to find classmates, organize
study groups, and coordinate study sessions. Created for CS 4750: Database Systems.

Built with Python, Flask, Jinja2, HTML, CSS, and JavaScript, with MySQL for
data storage.

## Status

Authentication, course enrollment, group discovery/management, and membership pages are
available. Group collaboration pages are under development.

## Run locally

Requires Python 3.10 or newer. Authentication and membership features require MySQL
and a private `.env` with `SECRET_KEY` and database settings. See
[database setup](database/README.md).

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

Open http://127.0.0.1:5002.

## GCP deployment

The app can be deployed from source to Cloud Run and connect to MySQL on Cloud SQL.
See [GCP deployment steps](docs/GCP_DEPLOYMENT.md). Cloud SQL is a billed service;
review the selected instance size and region before creating it. Never deploy `.env`
or commit database credentials.
