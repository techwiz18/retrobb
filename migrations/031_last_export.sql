-- RetroBB 031: when a member last downloaded their Data export (issue #190,
-- spec #184). One download per 24 hours; NULL means never.
ALTER TABLE users ADD COLUMN last_export_at VARCHAR(32) NULL DEFAULT NULL;
