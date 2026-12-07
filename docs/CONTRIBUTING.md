# Contributing

## Responsibilities

| Role | Area | Main files |
| --- | --- | --- |
| Person 1 | Group discovery and management | `routes/groups.py`, `templates/groups/` |
| Person 2 | Authentication and memberships | `routes/auth.py`, `routes/memberships.py` |
| Person 3 | Group details and collaboration | `routes/collaboration.py`, `templates/group_details.html` |
| Person 4 | Database and infrastructure | `db.py`, `database/`, deployment and database documentation |

These are coordination responsibilities, not a record of individual authorship.
Coordinate changes to shared templates, navigation, configuration, and database rules.

## Git workflow

Start from an updated `main` and create a branch for your change:

```bash
git switch main
git pull --ff-only origin main
git switch -c feature/your-change
```

Run the relevant tests, review your changes, commit, and push the branch. Open a
pull request to `main` with a short description and test results. Have a teammate
review it before merging. Do not force-push shared branches.

## Shared conventions

- Keep routes in their feature module and extend `base.html` for full pages.
- Use `url_for()` for links and the existing styles and accessible form labels.
- Reuse authentication and CSRF helpers from `routes/auth.py`.
- Use parameterized SQL and the existing table and column names.
- Commit related writes together, roll back on failure, and close database resources.
- Follow the group-locking rules for membership and capacity changes.
- Keep `.env`, `.local/`, credentials, and real student data out of Git.

See [database setup](../database/README.md) for configuration and
[the database contract](DATABASE.md) for schema, permissions, and transaction rules.

## Testing

With the virtual environment activated:

```bash
python -m unittest discover -s tests -v
```

Basic tests run without MySQL. Integration tests are skipped unless explicitly
enabled with the test database settings described in the database setup guide.
They use disposable databases, not application records.

Add tests for changed behavior and check affected pages in the browser. For
multi-user workflows, use separate browser profiles or a normal and private window
connected to the same running application.
