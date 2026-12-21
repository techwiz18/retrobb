-- RetroBB 034: passkey discoverable flag (spec #250, ticket #251). 1 only when
-- the browser reported the credential as a resident key at registration, so it
-- can sign a member in without a typed username. Existing rows default to 0
-- and keep working as a second factor.
ALTER TABLE mfa_credentials ADD COLUMN discoverable TINYINT(1) NOT NULL DEFAULT 0;
