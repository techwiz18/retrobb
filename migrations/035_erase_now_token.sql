-- RetroBB 035: "Erase my account now" link (#250). One row still stands for one
-- erasure request, so using or cancelling it retires both links, but each link
-- has its own token and only the SHA-256 hash is stored. Requests made before
-- this column have no erase-now link (NULL).
ALTER TABLE erasure_cancels ADD COLUMN erase_hash CHAR(64) NULL DEFAULT NULL, ADD UNIQUE KEY uniq_erasure_now_token (erase_hash);
