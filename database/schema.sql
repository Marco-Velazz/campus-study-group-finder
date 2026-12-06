-- Owner: Person 4 (Database and Infrastructure).
-- Target: MySQL 8.4, InnoDB. Run against a NEW, EMPTY database selected by
-- the client. This script does not create/drop databases or insert sample data.
-- Existing tables cause an error; this is not a migration or reset script.
-- MySQL DDL commits implicitly: inspect any partial setup before rerunning.
-- See docs/DATABASE.md for the approved rules and remaining transaction work.

SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
SET SESSION time_zone = '+00:00';

CREATE TABLE Users (
    user_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    name VARCHAR(100) NOT NULL,
    email VARCHAR(254) NOT NULL,
    password VARCHAR(255) NOT NULL COMMENT 'Password hash only - never plaintext',
    year VARCHAR(20) COLLATE utf8mb4_0900_as_cs NULL,
    major VARCHAR(100) NULL,
    PRIMARY KEY (user_id),
    CONSTRAINT uq_users_email UNIQUE (email),
    CONSTRAINT chk_users_name CHECK (CHAR_LENGTH(TRIM(name)) > 0),
    CONSTRAINT chk_users_email CHECK (CHAR_LENGTH(TRIM(email)) > 0),
    CONSTRAINT chk_users_password CHECK (CHAR_LENGTH(TRIM(password)) > 0),
    CONSTRAINT chk_users_year CHECK (
        year IS NULL OR year IN (
            'first_year', 'second_year', 'third_year',
            'fourth_year', 'graduate', 'other'
        )
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE Courses (
    course_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    department VARCHAR(20) NOT NULL,
    course_number VARCHAR(10) NOT NULL,
    course_name VARCHAR(200) NOT NULL,
    PRIMARY KEY (course_id),
    CONSTRAINT uq_courses_department_number UNIQUE (department, course_number),
    CONSTRAINT chk_courses_department CHECK (CHAR_LENGTH(TRIM(department)) > 0),
    CONSTRAINT chk_courses_number CHECK (CHAR_LENGTH(TRIM(course_number)) > 0),
    CONSTRAINT chk_courses_name CHECK (CHAR_LENGTH(TRIM(course_name)) > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE StudyGroups (
    group_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    creator_id INT UNSIGNED NOT NULL,
    course_id INT UNSIGNED NOT NULL,
    group_name VARCHAR(150) NOT NULL,
    description TEXT NULL,
    topic VARCHAR(150) NULL,
    maximum_size INT UNSIGNED NOT NULL,
    PRIMARY KEY (group_id),
    KEY idx_groups_creator (creator_id),
    KEY idx_groups_course (course_id),
    CONSTRAINT fk_groups_creator FOREIGN KEY (creator_id)
        REFERENCES Users (user_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_groups_course FOREIGN KEY (course_id)
        REFERENCES Courses (course_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT chk_groups_name CHECK (CHAR_LENGTH(TRIM(group_name)) > 0),
    CONSTRAINT chk_groups_capacity CHECK (maximum_size >= 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE StudySessions (
    session_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    group_id INT UNSIGNED NOT NULL,
    meeting_date DATE NOT NULL,
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,
    location VARCHAR(200) NULL,
    PRIMARY KEY (session_id),
    KEY idx_sessions_group_schedule (group_id, meeting_date, start_time),
    CONSTRAINT fk_sessions_group FOREIGN KEY (group_id)
        REFERENCES StudyGroups (group_id) ON DELETE CASCADE ON UPDATE RESTRICT,
    -- TIME can represent durations in MySQL; limit these fields to times of day.
    CONSTRAINT chk_sessions_start CHECK (
        start_time >= '00:00:00' AND start_time < '24:00:00'
    ),
    CONSTRAINT chk_sessions_end CHECK (
        end_time >= '00:00:00' AND end_time < '24:00:00'
    ),
    CONSTRAINT chk_sessions_order CHECK (end_time > start_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE GroupMessages (
    message_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    group_id INT UNSIGNED NOT NULL,
    sender_id INT UNSIGNED NOT NULL,
    message_text TEXT NOT NULL,
    sent_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (message_id),
    KEY idx_messages_group_sent (group_id, sent_at),
    KEY idx_messages_sender (sender_id),
    CONSTRAINT fk_messages_group FOREIGN KEY (group_id)
        REFERENCES StudyGroups (group_id) ON DELETE CASCADE ON UPDATE RESTRICT,
    CONSTRAINT fk_messages_sender FOREIGN KEY (sender_id)
        REFERENCES Users (user_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT chk_messages_text CHECK (CHAR_LENGTH(TRIM(message_text)) > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE StudyResources (
    resource_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    group_id INT UNSIGNED NOT NULL,
    uploader_id INT UNSIGNED NOT NULL,
    resource_name VARCHAR(200) NOT NULL,
    resource_url VARCHAR(2048) NOT NULL,
    uploaded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (resource_id),
    KEY idx_resources_group (group_id),
    KEY idx_resources_uploader (uploader_id),
    CONSTRAINT fk_resources_group FOREIGN KEY (group_id)
        REFERENCES StudyGroups (group_id) ON DELETE CASCADE ON UPDATE RESTRICT,
    CONSTRAINT fk_resources_uploader FOREIGN KEY (uploader_id)
        REFERENCES Users (user_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT chk_resources_name CHECK (CHAR_LENGTH(TRIM(resource_name)) > 0),
    CONSTRAINT chk_resources_url CHECK (CHAR_LENGTH(TRIM(resource_url)) > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE JoinRequests (
    request_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id INT UNSIGNED NOT NULL,
    group_id INT UNSIGNED NOT NULL,
    requested_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(16) COLLATE utf8mb4_0900_as_cs NOT NULL DEFAULT 'pending',
    PRIMARY KEY (request_id),
    KEY idx_requests_user_group (user_id, group_id),
    KEY idx_requests_group_status (group_id, status),
    CONSTRAINT fk_requests_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_requests_group FOREIGN KEY (group_id)
        REFERENCES StudyGroups (group_id) ON DELETE CASCADE ON UPDATE RESTRICT,
    CONSTRAINT chk_requests_status CHECK (status IN ('pending', 'approved', 'rejected'))
    -- No UNIQUE(user_id, group_id): the approved design allows request history.
    -- A later write workflow must prevent multiple pending requests for a pair.
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE Takes (
    user_id INT UNSIGNED NOT NULL,
    course_id INT UNSIGNED NOT NULL,
    PRIMARY KEY (user_id, course_id),
    KEY idx_takes_course (course_id),
    CONSTRAINT fk_takes_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_takes_course FOREIGN KEY (course_id)
        REFERENCES Courses (course_id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE Participates (
    user_id INT UNSIGNED NOT NULL,
    group_id INT UNSIGNED NOT NULL,
    PRIMARY KEY (user_id, group_id),
    KEY idx_participates_group (group_id),
    CONSTRAINT fk_participates_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_participates_group FOREIGN KEY (group_id)
        REFERENCES StudyGroups (group_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE SessionAttendance (
    session_id INT UNSIGNED NOT NULL,
    user_id INT UNSIGNED NOT NULL,
    attendance_status VARCHAR(16) COLLATE utf8mb4_0900_as_cs NOT NULL,
    PRIMARY KEY (session_id, user_id),
    KEY idx_attendance_user (user_id),
    CONSTRAINT fk_attendance_session FOREIGN KEY (session_id)
        REFERENCES StudySessions (session_id) ON DELETE CASCADE ON UPDATE RESTRICT,
    CONSTRAINT fk_attendance_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT chk_attendance_status CHECK (
        attendance_status IN ('attending', 'maybe', 'not_attending')
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
