-- Release-hook announcement record (plugin release-hook).
-- One row per repo + tag, written in the same transaction as its topic; the
-- stored topic_url survives a purged or deleted topic. No cascading FK.
CREATE TABLE IF NOT EXISTS `release_hook_announcements` (
    `id` INT UNSIGNED NOT NULL AUTO_INCREMENT,
    `repo` VARCHAR(190) NOT NULL,
    `tag` VARCHAR(100) NOT NULL,
    `topic_id` INT UNSIGNED NOT NULL DEFAULT 0,
    `topic_url` VARCHAR(255) NOT NULL DEFAULT '',
    `created_at` DATETIME NOT NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uniq_repo_tag` (`repo`, `tag`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
