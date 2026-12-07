# Deploy to Google Cloud

This project uses Cloud Run for Flask and Cloud SQL for MySQL. The app connects to
Cloud SQL through the Unix socket mounted by Cloud Run's Cloud SQL integration. Local
development continues to use `DB_HOST` and `DB_PORT`.

## Before creating resources

- Select a Google Cloud project and region, and confirm billing is enabled.
- Review the Cloud SQL estimate for that region and the instance's storage/backups.
  Cloud SQL is billed while the instance is running; Cloud Run has a separate usage
  charge and free tier.
- Enable Cloud Run, Cloud Build, Artifact Registry, Secret Manager, and Cloud SQL Admin
  APIs in the project.
- Create a Cloud SQL for MySQL 8.4 instance in the same region as Cloud Run. Use the
  smallest supported single-zone configuration suitable for a class demo; avoid HA and
  automatic storage growth beyond the intended limit unless needed.

## Prepare MySQL

1. Create the `study_group_finder` database with `utf8mb4` collation.
2. Apply `database/schema.sql` and `database/procedures.sql` using a database
   administrator account.
3. Create a separate application user with a long random password and grant only
   `SELECT`, `INSERT`, `UPDATE`, and `DELETE` on this schema, plus `EXECUTE` on
   `approve_join_request`. Use the host value accepted by Cloud SQL for the proxy
   connection (normally `%` for a Cloud SQL MySQL user); do not give the app user
   schema-management permissions.
4. Load the fictional development rows from `database/seed.sql` or
   `python -m database.load_seed` using the app credentials after the Cloud SQL
   connection is configured. Do not load the seed more than once.
5. Store the app password and a new random Flask `SECRET_KEY` in Secret Manager.

## Deploy the app

1. Give the Cloud Run runtime service account the Cloud SQL Client role and permission
   to access the two secrets.
2. Deploy from the repository root with Cloud Run source deployment. Set
   `--add-cloudsql-instances` to the Cloud SQL instance connection name
   (`PROJECT:REGION:INSTANCE`).
3. Set these runtime environment values in Cloud Run:

   - `DB_UNIX_SOCKET=/cloudsql/PROJECT:REGION:INSTANCE`
   - `DB_NAME=study_group_finder`
   - `DB_USER=study_group_app`
   - `SESSION_COOKIE_SECURE=true`
   - `DB_PASSWORD` and `SECRET_KEY` from Secret Manager

4. Make the Cloud Run service public only if the class demo needs unauthenticated
   access to the login page. User data remains behind app authentication.
5. Open the deployed `/healthz` endpoint, then register a new account and verify the
   core workflows. Seed accounts are fictional and have no usable login passwords.

Use the deployment URL, project/region, database instance name, and observed test
results in the final report. Do not claim group collaboration features or successful
multi-user tests until those features are implemented and checked.

## Cleanup

After the class demo, disable or delete the Cloud Run service and delete the Cloud SQL
instance if it is no longer needed. Confirm backups and retained storage are also
deleted so the project does not continue to incur charges.
