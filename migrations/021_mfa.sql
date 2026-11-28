-- RetroBB 020: MFA storage (spec #49, ticket #51). TOTP secrets live only as
-- Crypto envelopes; recovery codes only as SHA-256 hashes. Passkey material
-- is public and stored as-is.
CREATE TABLE IF NOT EXISTS mfa_credentials (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  factor_type VARCHAR(16) NOT NULL,
  label VARCHAR(64) NOT NULL DEFAULT '',
  secret_ciphertext TEXT NULL,
  credential_id VARCHAR(255) NULL,
  public_key TEXT NULL,
  sign_count INT NOT NULL DEFAULT 0,
  last_accepted_step INT NOT NULL DEFAULT 0,
  created_at VARCHAR(32) NOT NULL,
  last_used_at VARCHAR(32) NULL,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX idx_mfa_credentials_user ON mfa_credentials (user_id, factor_type);
CREATE TABLE IF NOT EXISTS mfa_recovery_codes (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  code_hash CHAR(64) NOT NULL,
  created_at VARCHAR(32) NOT NULL,
  used_at VARCHAR(32) NULL,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX idx_mfa_recovery_user ON mfa_recovery_codes (user_id, code_hash);
