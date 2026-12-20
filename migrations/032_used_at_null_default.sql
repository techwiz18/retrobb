-- Repair used_at columns whose default is the TEXT 'NULL' instead of SQL NULL.
-- A table built by hand or imported that way makes every `used_at IS NULL`
-- test false: reset and verification links read "invalid or expired" on
-- arrival, older links are never retired, and MFA recovery codes look spent.
-- Both statements are safe to re-run: MODIFY restates the shipped definition,
-- and the UPDATE only touches rows holding the literal text.
ALTER TABLE password_resets MODIFY COLUMN used_at VARCHAR(32) NULL DEFAULT NULL;
UPDATE password_resets SET used_at = NULL WHERE used_at = 'NULL';
ALTER TABLE email_verifications MODIFY COLUMN used_at VARCHAR(32) NULL DEFAULT NULL;
UPDATE email_verifications SET used_at = NULL WHERE used_at = 'NULL';
ALTER TABLE mfa_recovery_codes MODIFY COLUMN used_at VARCHAR(32) NULL DEFAULT NULL;
UPDATE mfa_recovery_codes SET used_at = NULL WHERE used_at = 'NULL';
