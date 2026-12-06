"""Transaction adapter for database approval; no HTTP or authentication logic."""


def approve_join_request(connection, actor_id, group_id, request_id):
    """Commit an approval and return request_id/group_id/user_id/status.

    Use an idle connection with autocommit off and a trusted authenticated actor.
    Caller closes the connection. Existing transactions are refused untouched.
    Connector errors propagate; never expose raw errors to website visitors.
    """
    if connection.in_transaction or connection.autocommit:
        raise ValueError('Approval requires an idle connection with autocommit disabled.')
    connection.start_transaction()
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('CALL approve_join_request(%s, %s, %s)',
                       (actor_id, group_id, request_id))
        result = cursor.fetchone()
        while cursor.nextset():
            if cursor.with_rows:
                cursor.fetchall()
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise
    finally:
        if cursor is not None:
            cursor.close()
