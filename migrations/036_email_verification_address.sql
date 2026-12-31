-- RetroBB 036: bind email-verification tokens to the address they were issued
-- for (issue #292, audit M-2), so a link mailed before an email change cannot
-- verify the new address. Existing rows stay NULL and fail closed.
ALTER TABLE email_verifications ADD COLUMN email VARCHAR(190) NULL DEFAULT NULL;
