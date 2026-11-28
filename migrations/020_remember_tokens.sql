-- Opt-in remember-me tokens (issue #27). One row per remembered browser.
-- Only the SHA-256 of the validator half is stored; the selector is public.
-- prev_hash/prev_at keep the just-rotated validator briefly so a concurrent
-- double-submit is not mistaken for a stolen cookie.
CREATE TABLE IF NOT EXISTS remember_tokens (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  selector CHAR(32) NOT NULL,
  validator_hash CHAR(64) NOT NULL,
  prev_hash CHAR(64) NULL,
  prev_at DATETIME NULL,
  expires_at DATETIME NOT NULL,
  created_at DATETIME NOT NULL,
  last_used_at DATETIME NULL,
  UNIQUE KEY uniq_remember_selector (selector),
  KEY idx_remember_user (user_id),
  KEY idx_remember_expiry (expires_at),
  CONSTRAINT fk_remember_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
