# Contributing as a team

The repository is a starting skeleton. Only the landing page is designed; every
feature route renders `templates/under_development.html`. There are no sample
records, feature forms, or feature implementations. Each owner will add their own
templates and replace their route stubs when ready.

## Ownership

| Developer | Starting files | Features to implement |
| --- | --- | --- |
| 1 — Database and Infrastructure | `db.py`, `database/`, `docs/DATABASE.md` | Schema, seed data, hosting, constraints, triggers, procedures, privileges, deployment |
| 2 — Core Study Groups | `routes/groups.py`, `static/css/groups.css` | Group discovery, filtering, CRUD, capacity display, initial session scheduling |
| 3 — Authentication and Memberships | `routes/auth.py`, `routes/memberships.py`, `static/css/auth.css`, `static/css/memberships.css` | Login/registration, sessions, course enrollment, memberships, join requests |
| 4 — Group Details and Collaboration | `routes/collaboration.py`, `static/css/collaboration.css` | Group details, members, sessions, messages, resources, attendance/RSVP |

Create feature templates in `templates/` as you implement them. The CSS files above
are comment-only starting points. Coordinate changes to shared files: `app.py`,
`base.html`, `index.html`, `under_development.html`, `404.html`, navbar/footer,
`style.css`, `main.js`, configuration, documentation, and tests.

## Git workflow

Use `feature/database`, `feature/groups`, `feature/auth-membership`, or
`feature/collaboration` for your assigned area.

Start from an updated main branch:

```bash
git switch main
git pull --ff-only origin main
git switch -c feature/groups
```

Substitute your own branch. To synchronize an existing feature branch, commit or
stash your current work, then run:

```bash
git fetch origin
git switch feature/groups
git merge origin/main
```

Resolve conflicts with the relevant owner. Run the tests, review `git diff` and
`git status`, and stage only intended files. Push your branch and open a pull request
to `main` describing the change and validation. Request review before merging.
Do not force-push shared branches or commit credentials.

## Routes and templates

The four Blueprints are already registered in `app.create_app()`. Keep routes in
the owning module. Blueprint names are `auth`, `groups`, `memberships`, and
`collaboration`; Python variables use the `_bp` suffix. Use snake_case functions.
Endpoints follow `<blueprint>.<function>`, such as `groups.find_groups`.
The README lists all existing URLs and endpoint names.

When implementing a page, replace its `render_template("under_development.html", ...)`
call with your own template. Full pages extend `base.html` and use its `title`,
`content`, `page_css`, and optional `page_js` blocks. Use `url_for()` for navigation,
assets, redirects, and form actions. Keep unknown URLs as 404s; add record lookup
and missing-record handling when implementing the numeric group routes.

Use shared CSS variables and classes such as `.button`, `.card`, `.grid`, `.field`,
`.page-heading`, and `.alert`. Add feature-specific styles to the assigned CSS file.
Preserve accessible labels, keyboard focus, and responsive layouts.

## Database and integration

Use the existing table and attribute names in [DATABASE.md](DATABASE.md).
`db.get_connection()` opens a connection only when explicitly called. Callers must
close cursors/connections and commit or roll back transactions. Never connect at
module import or startup. Pass named dictionaries/lists into Jinja; keep SQL out
of templates and retain autoescaping.

Coordinate these boundaries before implementation:

- Developer 1 defines database constraints and transaction requirements.
- Developer 2 owns group creation and its initial session; Developer 4 owns later
  session management. Agree on how group editing affects sessions.
- Developer 3 owns authentication, membership, and join-request actions. Developer 4
  owns the join-request interface and calls those endpoints.
- Developers 2 and 3 agree on capacity counts and creator membership. Enforce
  capacity transactionally when joining or approving requests.

Future writes require parameterized SQL, secure password hashes, server-side
validation/authentication/authorization, CSRF protection, and restricted database
privileges. Set a private `SECRET_KEY` before writing sessions or flash messages.
Keep `.env`, keys, credential JSON, and real student data out of Git.

## Checks

With the virtual environment active:

```bash
python -m unittest discover -s tests -v
```

The current tests need no database. Update the route expectations when replacing
development pages, and add meaningful tests for your implemented behavior.
