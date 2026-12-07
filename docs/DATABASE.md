# Database contract

Owner: **Person 4 — Database and Infrastructure**.

The schema implements the ten-table Milestone 1 design and the agreed database
specification. Table and attribute names are unchanged. MySQL 8.4 is the target;
all tables use InnoDB and `utf8mb4_0900_ai_ci` unless a column specifies otherwise.
See [setup and validation instructions](../database/README.md).

## Tables and column types

All fields are `NOT NULL` unless marked optional. Entity primary keys are
`INT UNSIGNED AUTO_INCREMENT`. All referencing ID fields are `INT UNSIGNED`.

| Table | Columns |
| --- | --- |
| Users | user_id PK; name VARCHAR(100); email VARCHAR(254); password VARCHAR(255); year VARCHAR(20), optional; major VARCHAR(100), optional |
| Courses | course_id PK; department VARCHAR(20); course_number VARCHAR(10); course_name VARCHAR(200) |
| StudyGroups | group_id PK; creator_id FK; course_id FK; group_name VARCHAR(150); description TEXT, optional; topic VARCHAR(150), optional; maximum_size INT UNSIGNED |
| StudySessions | session_id PK; group_id FK; meeting_date DATE; start_time TIME; end_time TIME; location VARCHAR(200), optional |
| GroupMessages | message_id PK; group_id FK; sender_id FK; message_text TEXT; sent_at DATETIME |
| StudyResources | resource_id PK; group_id FK; uploader_id FK; resource_name VARCHAR(200); resource_url VARCHAR(2048); uploaded_at DATETIME |
| JoinRequests | request_id PK; user_id FK; group_id FK; requested_at DATETIME; status VARCHAR(16) |
| Takes | user_id FK; course_id FK; composite PK (user_id, course_id) |
| Participates | user_id FK; group_id FK; composite PK (user_id, group_id) |
| SessionAttendance | session_id FK; user_id FK; attendance_status VARCHAR(16); composite PK (session_id, user_id) |

User references point to `Users.user_id`, including creator_id, sender_id, and
uploader_id. Course references point to `Courses.course_id`, group references to
`StudyGroups.group_id`, and session references to `StudySessions.session_id`.
IDs should not change; all foreign keys use `ON UPDATE RESTRICT`.

## Enforced by schema.sql

- Unique `Users.email` and unique `Courses(department, course_number)`.
- Composite keys prevent duplicate course enrollments, memberships, and RSVPs.
- Required parent records are enforced with foreign keys.
- `maximum_size >= 1`.
- Start/end times must be in the range 00:00:00 through 23:59:59, with end later
  than start. Sessions cannot run overnight.
- Join-request statuses: `pending`, `approved`, `rejected`; default `pending`.
- RSVP statuses: `attending`, `maybe`, `not_attending`; no default response.
- Optional year: `first_year`, `second_year`, `third_year`, `fourth_year`,
  `graduate`, or `other`.
- Status/year columns use case-sensitive, accent-sensitive, NO PAD collation
  `utf8mb4_0900_as_cs` so different capitalization and trailing spaces are rejected.
- Required name, email, password-hash, course, group-name, message, and resource
  text fields reject empty strings and strings containing only ordinary spaces.
  Broader whitespace normalization remains an application validation concern.
- Audit timestamps (`sent_at`, `uploaded_at`, `requested_at`) default to
  `CURRENT_TIMESTAMP` and are never automatically changed on update.

Join requests deliberately have no unique constraint on `(user_id, group_id)`:
Milestone 1 allows repeated requests over time. Indexes support group/course,
creator, schedule, message, request-status, and relationship lookups. Additional
performance indexes should be justified by real queries later.

## Deletion rules

| Referenced record deleted | Schema behavior |
| --- | --- |
| StudyGroups | CASCADE to its sessions, messages, resources, join requests, and memberships; session deletion also removes attendance |
| StudySessions | CASCADE to its attendance |
| Users | RESTRICT while any related records reference the user |
| Courses | RESTRICT while Takes or StudyGroups reference the course |

Removing a row from `Takes` only removes enrollment. Removing a row from
`Participates` only removes membership: future-session RSVP cleanup requires an
explicit transaction because attendance has no foreign key to Participates.
Account deletion is outside the initial application scope.

## Approved rules requiring later implementation

These rules are agreed, but they are **not enforced by this schema alone**.
Approval is now implemented by the procedure described below; other workflows remain pending:

- Group creation inserts the group, creator membership, and first session in one
  transaction. The creator counts toward capacity and cannot leave their group.
- Other students join through requests. Only the creator can approve/reject them.
- Approval checks pending status, existing membership, and available capacity,
  then inserts Participates and updates JoinRequests in the same transaction.
- Only one pending request per user/group may exist at a time. Preserve earlier
  approved/rejected requests. Existing members cannot submit another request.
- Capacity updates cannot reduce the limit below the current member count.
- Approval and capacity updates must coordinate locks on the same group row so
  concurrent changes cannot overfill the group.
- Leaving removes membership and future-session RSVPs together.
- Joining does not require a Takes row for that course.
- Member-only collaboration/RSVP access, creator-only mutations, authentication,
  CSRF checks, password hashing, email normalization, full text validation, and
  HTTP/HTTPS resource URL validation belong to the feature write paths.

The membership-approval procedure is implemented in `database/procedures.sql`,
with transaction ownership handled by `database.membership.approve_join_request`.
It provides a second advanced SQL type alongside CHECK constraints. Creator
permission, pending status, membership, and capacity are checked under locks;
membership insertion and request approval commit together through the adapter.
See [integration contract and error codes](#membership-approval).

The other workflow rules above still require implementation. Direct table writes
can bypass approval, and capacity updates must follow the same group-lock protocol.
There are no triggers yet. The local application account has row CRUD privileges
and EXECUTE on this procedure, which runs with invoker privileges.

## Dates, credentials, and connections

Store meeting dates/times as campus local time (America/New_York). Store audit
timestamps in UTC. `DATETIME` does not store a time zone. Both the schema import
and application connections in `db.py` set `time_zone = '+00:00'`. Run with strict SQL mode and zero-date checks enabled.

`Users.password` stores only a secure password hash. The database can require a
nonempty value but cannot establish that a supplied string is a valid hash.
Never commit credentials, private keys, or real student records.

`db.get_connection()` remains on-demand and is never called by Flask startup.
It reads DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, and DB_NAME from the environment.
The app loads local `.env` values through python-dotenv. Callers own connections,
cursors, and transactions; autocommit is disabled.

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

For future writes, commit only after all related statements succeed, roll back on
failure, and close resources in finally blocks. Use handwritten parameterized SQL;
allowlist any dynamic SQL identifiers. Never display raw connector errors to users.

## Feature boundaries

- Database/infrastructure owns the schema, connection configuration, database
  procedures/constraints, grants, hosting, and validation evidence.
- Core study groups owns discovery, CRUD, and initial session creation.
- Authentication/memberships owns Users operations, Takes, Participates, and
  JoinRequests workflows and shared authentication helpers.
- Collaboration owns later session management, attendance, messages, resources,
  and member/request displays. It calls membership-owned request endpoints.

## References

- [MySQL CHECK constraints](https://dev.mysql.com/doc/refman/8.4/en/create-table-check-constraints.html)
- [MySQL foreign keys and deletion actions](https://dev.mysql.com/doc/refman/8.4/en/create-table-foreign-keys.html)

## Seed data reference

| Table | Rows | Coverage |
| --- | ---: | --- |
| Users | 100 | Fictional students across five majors; 20 have no group membership |
| Courses | 200 | CS, DS, ECON, MATH, and STAT catalog entries |
| StudyGroups | 30 | 10 full groups, 20 with room, including 5 creator-only groups |
| StudySessions | 75 | 50 past and 25 upcoming sessions across four campus locations |
| GroupMessages | 100 | Study-planning messages written by group members |
| StudyResources | 50 | Links to public course catalogs and UVA Library research guides |
| JoinRequests | 135 | 75 approved, 30 pending, 30 rejected; repeated-request history |
| Takes | 400 | Four course enrollments per fictional student |
| Participates | 105 | Every creator is included and counts toward capacity |
| SessionAttendance | 275 | All three response statuses, plus 25 member/session pairs without a response |

Group 1 (CS 4750) is full, group 2 (CS 3120) has room, and group 5 (CS 3710)
has only its creator and no sessions or collaboration activity. There are 170
courses with no groups, supporting empty-search results. This is a development
and demonstration dataset, not a production-scale performance benchmark.

### Sources and fictional records

Course identifiers and titles were checked against these public UVA Hoos' List
catalog pages on **2026-12-05**. Only identifiers and titles are included; course
descriptions, instructors, and student records were not copied.

| Department | Selected courses | Source |
| --- | ---: | --- |
| CS | 50 | [Computer Science](https://hooslist.virginia.edu/CourseCatalog/Group/GCASCompSci) |
| DS | 30 | [Data Science](https://hooslist.virginia.edu/CourseCatalog/Group/DataScience) |
| ECON | 55 | [Economics](https://hooslist.virginia.edu/CourseCatalog/Group/Economics) |
| MATH | 40 | [Mathematics](https://hooslist.virginia.edu/CourseCatalog/Group/Mathematics) |
| STAT | 25 | [Statistics](https://hooslist.virginia.edu/CourseCatalog/Group/Statistics) |

This is a selected catalog subset, including historical entries, not a complete
UVA catalog or a claim that every course is offered in Fall 2026. Among the retrieved
entries, regular subject courses were prioritized over independent study and
special-topic entries. Each department's records are sorted by course number.
Resource links also include [UVA Library research guides](https://guides.lib.virginia.edu/).

All names, enrollments, memberships, messages, requests, RSVPs, and meeting plans
are fictional. Campus locations do not represent room reservations. Emails use
`example.invalid`. Each account contains an independently salted Werkzeug scrypt
hash of a discarded random password; there is no shared demo password or usable
login credential. The authentication owner can provision test logins separately.
No website templates or feature routes are populated by the seed loader.


## Membership approval

Install once after the schema, using an administrator in the selected database:

```sql
SOURCE database/procedures.sql;
SOURCE database/privileges.sql;
```

The local development database already has this procedure installed. The script
intentionally fails if it exists; do not drop it automatically during startup.
`privileges.sql` targets the local `study_group_app@localhost` account, which must
already exist. Other installations must grant EXECUTE to their own app account.

Feature code can call the transaction adapter with a fresh connection:

```python
from db import get_connection
from database.membership import approve_join_request

connection = get_connection()
try:
    result = approve_join_request(connection, authenticated_user_id, group_id, request_id)
finally:
    connection.close()
```

The authenticated user ID must come from the server's session, never a submitted
actor ID. Authentication, HTTP endpoints, CSRF protection, and UI remain the feature
owners' work. The procedure checks that this actor is the group's creator.

Success returns `request_id`, `group_id`, `user_id`, and `status='approved'` after
committing membership and request changes together. The adapter rolls back on any
error and refuses existing transactions without changing them. It requires
`autocommit=False`. A direct SQL caller must also disable autocommit and commit on
success or roll back on any error; the procedure itself never commits or rolls back.

| MySQL error | Meaning |
| --- | --- |
| 30001 | Autocommit must be disabled |
| 30002 | Null or zero identifier |
| 30003 | Group does not exist |
| 30004 | Actor is not the creator |
| 30005 | Request does not exist in this group |
| 30006 | Request is no longer pending |
| 30007 | Requester is already a member |
| 30008 | Creator membership is missing; repair the group setup |
| 30009 | Group is full |

Feature code should map errors to appropriate messages without displaying raw
connector text. Deadlocks (1213) and lock timeouts (1205) propagate after rollback;
any retry must repeat the entire operation with a fresh transaction.

The group row is locked before the request and memberships. Concurrent approvals
through this procedure cannot exceed capacity. Future membership changes and
capacity updates must lock the same group row first and validate their changes.
Direct CRUD privileges still allow bypassing these rules; this procedure is not a
replacement for correctly implemented feature write paths. It uses SQL SECURITY
INVOKER and does not grant callers administrator rights.

Only the selected request is approved; historical requests are preserved. Preventing
multiple pending requests remains the request-creation workflow's responsibility.
Creators must already have membership, and course enrollment is not required.

All 44 tests passed on MySQL 8.4, including 12 approval tests covering authorization,
full groups, repeated approvals, rollback after an injected update failure, existing
transactions, stale snapshots, and two concurrent requests for one remaining spot.
Tests use disposable databases and do not approve development seed requests.

Locking follows the [MySQL locking-read documentation](https://dev.mysql.com/doc/refman/8.4/en/innodb-locking-reads.html).

## Collaboration and scheduling

Group details, messages, resources, and attendance are member-only. Group creators
can add, edit, and delete sessions; deleting a session cascades its attendance.
Members can send messages, share HTTP/HTTPS links, and set or clear their own RSVP.
Writes require CSRF and lock the group before checking membership or modifying
sessions, coordinating with membership changes. Editing a session retains RSVPs.

Discovery filters weekday (Monday=0), start-time range (inclusive), and location
substring against the same session. Results show the earliest matching session,
including historical sessions. Without schedule filters, groups without sessions
remain visible. My groups and group details show upcoming sessions using Eastern
time, including daylight-saving changes. Audit timestamps remain UTC.

These workflows are implemented in routes/collaboration.py, routes/groups.py, and
routes/memberships.py. Earlier pending-work notes describe the original plan;
group creation, approval/rejection, capacity edits, leaving, and collaboration
access controls are now implemented. Shared deployment and backups remain pending.
