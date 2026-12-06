# Database setup

MySQL 8.4 stores the application's ten tables. The development dataset contains
1,470 records. See the [database reference](../docs/DATABASE.md) for table definitions,
seed sources, approval rules, and error codes.

## New database

Using a MySQL administrator account, run these commands from the repository root
in the MySQL client. Use a new, empty database:

```sql
CREATE DATABASE study_group_finder
    CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE study_group_finder;
SOURCE database/schema.sql;
SOURCE database/procedures.sql;
```

Create an application account with a private password, then apply
`database/privileges.sql`. That file targets `study_group_app@localhost`; adjust it
if your account differs. Use MySQL's strict SQL mode with zero-date checks enabled.

Copy `.env.example` to `.env` and set the database connection values. With the
Python virtual environment activated, load the development data:

```text
python -m database.load_seed
```

The loader requires empty tables and rolls back on failure. Do not import
`seed.sql` directly or rerun the schema on an existing database. Seed accounts are
fictional and have no usable login passwords.

## Existing local server

The configured Windows instance uses `127.0.0.1:3307` and already contains the schema,
procedure, and seed data. From the repository root, with the environment activated:

```text
python -m database.local_mysql status
python -m database.local_mysql start
python -m database.local_mysql stop
```

Stopping preserves the data. Start the server again after restarting Windows.
This helper manages the installed instance; it does not install MySQL in new clones.

Credentials are in `.env`; runtime and data files are in `.local/mysql/`. Both are
excluded from Git. Keep them private and retain `.local/mysql/` to preserve the
database. This server is local to this computer, not shared with the team.

## Tests

```text
python -m unittest discover -s tests -v
```

Database tests are skipped unless these environment variables are set:

```text
RUN_MYSQL_SCHEMA_TESTS=1
SCHEMA_TEST_HOST=127.0.0.1
SCHEMA_TEST_PORT=3307
SCHEMA_TEST_USER=<test administrator>
SCHEMA_TEST_PASSWORD=<private password>
```

Use the port for your server and an account allowed to create and drop databases.
Tests create and remove isolated test databases; application data is untouched.
All 44 tests passed on MySQL 8.4.
