-- Per-forum view/reply/start matrix by built-in group (issue #64).
-- A missing row, or a NULL column, inherits the group default in
-- core/ForumAccess.php; the nesting work (#67) makes that "inherit" mean
-- the parent forum. Upgrade therefore preserves today's behaviour with no
-- backfill.
CREATE TABLE IF NOT EXISTS forum_permissions (
  id INT AUTO_INCREMENT PRIMARY KEY,
  forum_id INT NOT NULL,
  group_name VARCHAR(20) NOT NULL,
  can_view TINYINT NULL,
  can_reply TINYINT NULL,
  can_start TINYINT NULL,
  UNIQUE KEY uniq_forum_group (forum_id, group_name),
  FOREIGN KEY (forum_id) REFERENCES forums(id) ON DELETE CASCADE
);
