-- Soft deletions (issue #65). A deleted post or topic keeps its row: the
-- `deleted` flag hides it from listings, topic pages, search and counters,
-- and records who hid it and when so staff can restore or purge it.
-- Private messages keep their own recover flags; these columns are new.
ALTER TABLE posts ADD COLUMN deleted TINYINT NOT NULL DEFAULT 0;
ALTER TABLE posts ADD COLUMN deleted_by INT NULL DEFAULT NULL;
ALTER TABLE posts ADD COLUMN deleted_at VARCHAR(32) NULL DEFAULT NULL;
ALTER TABLE topics ADD COLUMN deleted TINYINT NOT NULL DEFAULT 0;
ALTER TABLE topics ADD COLUMN deleted_by INT NULL DEFAULT NULL;
ALTER TABLE topics ADD COLUMN deleted_at VARCHAR(32) NULL DEFAULT NULL;
