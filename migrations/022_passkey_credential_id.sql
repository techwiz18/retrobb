-- RetroBB 021: a WebAuthn credential id may exist only once (spec #49, ticket
-- #57). TOTP rows keep NULL, and MySQL allows many NULLs in a unique index.
CREATE UNIQUE INDEX idx_mfa_credential_id ON mfa_credentials (credential_id);
