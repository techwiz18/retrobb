-- RetroBB 024: email verification (ticket #60). Adding the column gives every
-- existing row the default of 1, so an upgrade verifies nobody out; the default
-- then flips to 0 so accounts created later (registration) start unverified.
ALTER TABLE users ADD COLUMN email_verified TINYINT NOT NULL DEFAULT 1;
ALTER TABLE users MODIFY COLUMN email_verified TINYINT NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS email_verifications (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  token_hash CHAR(64) NOT NULL,
  expires_at VARCHAR(32) NOT NULL,
  created_at VARCHAR(32) NOT NULL,
  used_at VARCHAR(32) NULL,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX idx_email_verifications_user ON email_verifications (user_id, expires_at);
CREATE INDEX idx_email_verifications_token ON email_verifications (token_hash);
