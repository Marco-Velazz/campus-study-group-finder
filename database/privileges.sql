-- Apply after creating the application account and installing procedures.sql.

GRANT SELECT, INSERT, UPDATE, DELETE
    ON study_group_finder.* TO 'study_group_app'@'localhost';

-- No CREATE, ALTER, DROP, GRANT OPTION, FILE, or access to other databases.

-- Install procedures.sql before applying this grant.
GRANT EXECUTE ON PROCEDURE study_group_finder.approve_join_request
    TO 'study_group_app'@'localhost';
