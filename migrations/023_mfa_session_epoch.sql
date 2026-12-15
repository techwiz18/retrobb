-- RetroBB 023: per-account MFA epoch (spec #49). An MFA reset bumps it so the
-- target's sessions minted before the reset are evicted: a stolen cookie
-- cannot survive the reset and re-enrol its own factor. Re-runs swallow the
-- duplicate column.
ALTER TABLE users ADD COLUMN mfa_epoch INT NOT NULL DEFAULT 0;
