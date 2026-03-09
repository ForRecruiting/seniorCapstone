CREATE TABLE `Users`(
    `UserId` VARCHAR(255) NOT NULL,
    `Fname` VARCHAR(255) NOT NULL,
    `Lname` VARCHAR(255) NOT NULL,
    `Email` VARCHAR(255) NOT NULL,
    PRIMARY KEY(`UserId`),
    UNIQUE KEY `users_email_unique`(`Email`)
);

CREATE TABLE `Projects`(
    `projectId` INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    `UserId` VARCHAR(255) NOT NULL,
    `Title` VARCHAR(255) NOT NULL,
    `Summary` VARCHAR(255) NOT NULL,
    CONSTRAINT `projects_userid_foreign`
        FOREIGN KEY(`UserId`) REFERENCES `Users`(`UserId`)
        ON DELETE CASCADE
);

CREATE TABLE `StepEvent`(
    `EventId` INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    `ProjectId` INT UNSIGNED NOT NULL,
    `EventType` VARCHAR(255) NOT NULL,
    `Number` INT NOT NULL,
    `Description` TEXT NULL,
    `EventTime` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT `stepevent_projectid_foreign`
        FOREIGN KEY(`ProjectId`) REFERENCES `Projects`(`projectId`)
        ON DELETE CASCADE
);

CREATE TABLE `ComponentEvent`(
    `EventId` INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    `ProjectId` INT UNSIGNED NOT NULL,
    `EventType` VARCHAR(255) NOT NULL,
    `Name` VARCHAR(255) NOT NULL,
    `Description` TEXT NULL,
    `EventTime` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT `componentevent_projectid_foreign`
        FOREIGN KEY(`ProjectId`) REFERENCES `Projects`(`projectId`)
        ON DELETE CASCADE
);

-- Helpful index for replay
CREATE INDEX idx_step_project_time ON StepEvent(ProjectId, EventTime);
CREATE INDEX idx_component_project_time ON ComponentEvent(ProjectId, EventTime);

-- Create user
INSERT INTO Users (UserId, Fname, Lname, Email)
VALUES ('user-123', 'Ahmed', 'Kiel-Kamil', 'ahmed@example.com');

-- Create project
INSERT INTO Projects (UserId, Title, Summary)
VALUES ('user-123', 'Deployment Tracker', 'Tracks step and component progress');

-- Get project id
SET @pid = LAST_INSERT_ID();

-- ======================
-- Step events
-- ======================

INSERT INTO StepEvent (ProjectId, EventType, Number, Description, EventTime)
VALUES 
(@pid, 'create_step', 0, 'Set up environment', '2025-02-15 10:00:00'),
(@pid, 'create_step', 1, 'Deploy backend', '2025-02-15 10:01:00'),
(@pid, 'create_step', 2, 'Deploy frontend', '2025-02-15 10:02:00'),
(@pid, 'start_step', 0, NULL, '2025-02-15 10:05:00'),
(@pid, 'complete_step', 0, NULL, '2025-02-15 10:10:00'),
(@pid, 'complete_step', 1, NULL, '2025-02-15 10:20:00');

-- ======================
-- Component events
-- ======================

INSERT INTO ComponentEvent (ProjectId, EventType, Name, Description, EventTime)
VALUES
(@pid, 'create_component', 'API', 'REST API service', '2025-02-15 10:03:00'),
(@pid, 'create_component', 'Web UI', 'React frontend', '2025-02-15 10:04:00'),
(@pid, 'update_component', 'API', 'REST API v2 with auth', '2025-02-15 10:15:00');
