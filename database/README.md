# Database work area

Developer 1 owns this directory. Every `.sql` file is currently a comment-only
placeholder; nothing is executed by Flask, tests, or application startup.

| File | Intended purpose |
| --- | --- |
| `schema.sql` | Approved ten-table schema, keys, relationships, CHECK constraints |
| `seed.sql` | Reproducible development data after the schema exists |
| `triggers.sql` | Required database triggers and their invariants |
| `procedures.sql` | Required stored procedures and parameter/result contracts |
| `privileges.sql` | Restricted database accounts and grants, without credentials |

See [the database contract](../docs/DATABASE.md) for exact names. The database
team will define data types, status values, and cascading behavior.
No migrations, ORM, schema generation, or automatic initialization are included.

Before integration, document the chosen MySQL version, explicit manual installation
order, reset/seed procedure, transaction boundaries, timezone policy, and required
privileges here. Coordinate constraints with feature owners before enabling writes.
