-- Run once with a MySQL administrator. Replace all password placeholders first.
-- If a name already exists, this intentionally fails; do not drop an existing database.
CREATE DATABASE phishguard CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'phishguard_migrate'@'127.0.0.1' IDENTIFIED BY 'REPLACE_MIGRATION_PASSWORD';
GRANT ALL PRIVILEGES ON phishguard.* TO 'phishguard_migrate'@'127.0.0.1';
CREATE USER 'phishguard_app'@'127.0.0.1' IDENTIFIED BY 'REPLACE_RUNTIME_PASSWORD';
GRANT SELECT, INSERT, UPDATE, DELETE ON phishguard.* TO 'phishguard_app'@'127.0.0.1';
CREATE USER 'phishguard_backup'@'127.0.0.1' IDENTIFIED BY 'REPLACE_BACKUP_PASSWORD';
GRANT SELECT, SHOW VIEW, TRIGGER ON phishguard.* TO 'phishguard_backup'@'127.0.0.1';
