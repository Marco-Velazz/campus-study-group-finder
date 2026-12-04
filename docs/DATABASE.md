# Database contract

Owner: **Developer 1 — Database and Infrastructure**. The previously approved
normalized design is authoritative. This skeleton does not implement or redesign
it. Preserve these exact table and attribute names, including capitalization:

```text
Users(user_id, name, email, password, year, major)
Courses(course_id, department, course_number, course_name)
StudyGroups(group_id, creator_id, course_id, group_name, description, topic, maximum_size)
StudySessions(session_id, group_id, meeting_date, start_time, end_time, location)
GroupMessages(message_id, group_id, sender_id, message_text, sent_at)
StudyResources(resource_id, group_id, uploader_id, resource_name, resource_url, uploaded_at)
JoinRequests(request_id, user_id, group_id, requested_at, status)
Takes(user_id, course_id)
Participates(user_id, group_id)
SessionAttendance(session_id, user_id, attendance_status)
```

Data types, lengths, keys, CHECK constraints, permitted statuses, indexes, triggers,
stored procedures, and deletion behavior must come from the database team's design.
`Users.password` must contain
a secure password hash, never a plaintext password. Retain its existing name.

## Connection lifecycle

The app factory loads environment variables with `python-dotenv`. `db.py` reads
`DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, and `DB_NAME` on each explicit call
to `get_connection()`. Host, user, password, and database must be nonempty. Port
defaults to 3306 and must be in 1–65535. Missing configuration raises `RuntimeError`
before any network operation. Connector errors propagate for controlled handling.

Do not call the helper at module scope or in application startup. Open connections
inside future request/service operations, use a dictionary cursor when passing
rows to templates, and close both cursor and connection in `finally` blocks.

Example future read pattern (documentation only; not used by the skeleton):

```python
from db import get_connection

connection = get_connection()
cursor = None
try:
    cursor = connection.cursor(dictionary=True)
    cursor.execute(
        "SELECT course_id, department, course_number, course_name "
        "FROM Courses WHERE course_id = %s",
        (course_id,),
    )
    course = cursor.fetchone()
finally:
    if cursor is not None:
        cursor.close()
    connection.close()
```

Autocommit is disabled. For a future write, execute all related statements on one
connection, `commit()` only after the operation succeeds, and `rollback()` on an
exception before closing. Closing a read connection ends its outstanding transaction.
Coordinate locking with Developer 1 for concurrent membership/capacity changes.
Do not swallow errors, report false success, or show raw connector errors to users.

## Feature boundaries

| Feature owner | Main tables / responsibilities |
| --- | --- |
| Developer 2 | StudyGroups CRUD; Courses lookup; initial StudySessions creation; read capacity from Participates |
| Developer 3 | Users, Takes, Participates, JoinRequests; session identity; authorization helpers |
| Developer 4 | StudySessions after creation, SessionAttendance, GroupMessages, StudyResources; member/request display reads |

Developer 1 owns the schema and infrastructure for all tables. Developers 2–4 own
their application queries. Use handwritten parameterized SQL with connector `%s`
placeholders and separate values; never f-strings, interpolation, or concatenation
of user input. Allowlist dynamic column/order identifiers because they cannot be
parameterized as values.

Before writes are enabled, agree on:

- Whether the creator also receives a Participates row and counts toward capacity.
- Whether joining is immediate or requires an approved JoinRequests row; the schema
  has no group visibility/join-policy column, so do not silently add one.
- Allowed values and transitions for JoinRequests.status and attendance_status.
- Creator deletion/leave policy and cleanup of all dependent records.
- A transactional capacity check that handles simultaneous joins and approvals.
- How group editing affects existing sessions; Developer 2 creates the first session
  atomically with the group, while Developer 4 owns later session management.
- Storage/timezone rules. Agree on validation, display, and timezone handling
  when implementing session scheduling.

## Configuration and deployment

Use a restricted application MySQL account; reserve schema/grant changes for an
administrative process. Coordinate GCP hosting, TLS or Cloud SQL connection details,
secret management, and production serving separately. The current connector helper
is a minimal foundation and does not select a GCP product or deployment strategy.

Never commit `.env`, credential JSON, private keys, real passwords, real student
data, or credential-bearing database exports. `.env.example` contains names and
non-secret defaults only. See `database/README.md` for SQL file ownership.
