-- RetroBB 030: Pending erasure (issue #189, spec #184, ADR 0008). A member who
-- asks to erase their own account is marked with the request time; erasure runs
-- 14 days later unless they cancel. The cancel link is a single-use token whose
-- SHA-256 hash alone is stored, issued and throttled like a password reset.
ALTER TABLE users ADD COLUMN erasure_requested_at DATETIME NULL DEFAULT NULL;
CREATE TABLE IF NOT EXISTS erasure_cancels (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  token_hash CHAR(64) NOT NULL,
  expires_at DATETIME NOT NULL,
  created_at DATETIME NOT NULL,
  used_at DATETIME NULL,
  UNIQUE KEY uniq_erasure_cancel_token (token_hash),
  KEY idx_erasure_cancel_user (user_id, created_at),
  CONSTRAINT fk_erasure_cancel_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
