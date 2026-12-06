-- Person 4: install once after schema.sql. No DROP or automatic startup install.
-- Caller owns transaction: autocommit OFF, commit success, rollback ANY error.
-- actor_id must come from trusted authentication. Prefer membership.py adapter.
DELIMITER $$
CREATE PROCEDURE approve_join_request(IN p_actor_id INT UNSIGNED, IN p_group_id INT UNSIGNED, IN p_request_id INT UNSIGNED)
SQL SECURITY INVOKER
MODIFIES SQL DATA
BEGIN
    DECLARE v_creator INT UNSIGNED DEFAULT NULL;
    DECLARE v_capacity INT UNSIGNED;
    DECLARE v_user INT UNSIGNED DEFAULT NULL;
    DECLARE v_status VARCHAR(16);
    DECLARE v_count INT;
    DECLARE v_member INT;
    DECLARE v_creator_member INT;
    IF @@session.autocommit <> 0 THEN
        SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30001, MESSAGE_TEXT='TRANSACTION_REQUIRED';
    END IF;
    IF p_actor_id IS NULL OR p_actor_id=0 OR p_group_id IS NULL OR p_group_id=0 OR p_request_id IS NULL OR p_request_id=0 THEN
        SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30002, MESSAGE_TEXT='INVALID_ARGUMENT';
    END IF;
    -- All membership/capacity writers must lock the group row FIRST.
    SELECT creator_id, maximum_size INTO v_creator, v_capacity
      FROM StudyGroups WHERE group_id=p_group_id FOR UPDATE;
    IF v_creator IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30003, MESSAGE_TEXT='GROUP_NOT_FOUND';
    END IF;
    IF v_creator<>p_actor_id THEN
        SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30004, MESSAGE_TEXT='NOT_GROUP_CREATOR';
    END IF;
    SELECT user_id, status INTO v_user, v_status FROM JoinRequests
      WHERE request_id=p_request_id AND group_id=p_group_id FOR UPDATE;
    IF v_user IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30005, MESSAGE_TEXT='REQUEST_NOT_FOUND';
    END IF;
    IF v_status<>'pending' THEN
        SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30006, MESSAGE_TEXT='REQUEST_NOT_PENDING';
    END IF;
    -- Current locking read, including when the caller has an older snapshot.
    SELECT COUNT(*), COALESCE(SUM(user_id=v_user),0), COALESCE(SUM(user_id=v_creator),0)
      INTO v_count, v_member, v_creator_member FROM Participates
      WHERE group_id=p_group_id FOR UPDATE;
    IF v_member>0 THEN
        SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30007, MESSAGE_TEXT='ALREADY_MEMBER';
    END IF;
    IF v_creator_member=0 THEN
        SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30008, MESSAGE_TEXT='CREATOR_MEMBERSHIP_MISSING';
    END IF;
    IF v_count>=v_capacity THEN
        SIGNAL SQLSTATE '45000' SET MYSQL_ERRNO=30009, MESSAGE_TEXT='GROUP_FULL';
    END IF;
    INSERT INTO Participates (user_id,group_id) VALUES (v_user,p_group_id);
    UPDATE JoinRequests SET status='approved' WHERE request_id=p_request_id;
    SELECT p_request_id AS request_id, p_group_id AS group_id, v_user AS user_id, 'approved' AS status;
END$$
DELIMITER ;
