-- Sub-forums (issue #67): a forum may sit under another forum in the same
-- category. NULL means top level, so every existing forum keeps its place and
-- a pre-nesting board needs no backfill. Depth (max 3) and cycles are enforced
-- by the model, not the schema.
ALTER TABLE forums ADD COLUMN parent_id INT NULL;
CREATE INDEX idx_forums_parent ON forums (parent_id);
