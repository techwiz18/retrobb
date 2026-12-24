-- RetroBB 029: ban fingerprint (issue #187, ADR 0008). An active ban on an
-- erased member keeps a salted one-way hash of their email, never the email.
ALTER TABLE bans ADD COLUMN email_fingerprint CHAR(64) NULL DEFAULT NULL;
CREATE INDEX idx_bans_fingerprint ON bans (email_fingerprint);
