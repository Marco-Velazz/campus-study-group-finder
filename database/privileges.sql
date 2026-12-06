-- Owner: Person 4 (Database and Infrastructure).
-- Run as the administrator AFTER creating study_group_app@localhost with a
-- privately generated password. No credentials belong in this file.
-- Local development only: the MySQL server listens on 127.0.0.1.
-- Application access is limited to row operations in this project's database.

GRANT SELECT, INSERT, UPDATE, DELETE
    ON study_group_finder.* TO 'study_group_app'@'localhost';

-- No CREATE, ALTER, DROP, GRANT OPTION, FILE, or access to other databases.

-- Install procedures.sql before applying this grant.
GRANT EXECUTE ON PROCEDURE study_group_finder.approve_join_request
    TO 'study_group_app'@'localhost';
