-- Re-run guard for the board importers (issue #62). Every imported source row
-- records its local id here, so a retried or resumed import skips what it
-- already created instead of duplicating it. `source` identifies the source
-- board (type + database + table prefix), `entity` the row type (user,
-- category, forum, topic, post). parent_local_id is unused by the flattened
-- importers and is where a nested forum will record its parent forum.
CREATE TABLE IF NOT EXISTS import_links (
  source VARCHAR(64) NOT NULL,
  entity VARCHAR(20) NOT NULL,
  source_id INT NOT NULL,
  local_id INT NOT NULL,
  parent_local_id INT NULL,
  PRIMARY KEY (source, entity, source_id)
);
