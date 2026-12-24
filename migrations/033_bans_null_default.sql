-- Repair bans date columns whose default is the TEXT 'NULL' instead of SQL NULL.
-- A table built by hand or imported that way stores the text on every new ban,
-- so `lifted_at IS NULL` is false and the ban reads as lifted. The app now
-- treats only a real timestamp as lifting a ban (Moderation::IN_FORCE); this
-- restores the column itself and resets rows already holding the text.
-- Safe to re-run: MODIFY restates the shipped definition, and the UPDATE only
-- touches rows holding the literal text.
ALTER TABLE bans MODIFY COLUMN lifted_at VARCHAR(32) NULL DEFAULT NULL;
UPDATE bans SET lifted_at = NULL WHERE lifted_at = 'NULL';
ALTER TABLE bans MODIFY COLUMN expires_at VARCHAR(32) NULL DEFAULT NULL;
UPDATE bans SET expires_at = NULL WHERE expires_at = 'NULL';
