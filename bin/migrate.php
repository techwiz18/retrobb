<?php
declare(strict_types=1);
// RetroBB migrator (MySQL 8+ / MariaDB 10.6+). Usage:
//   php bin/migrate.php            (migrate only)
//   php bin/migrate.php --seed     (migrate + demo seed)
//
// Thin CLI wrapper around RetroBB\Core\Migrator. A direct web request is
// refused so a host without working .htaccess can't run migrations.
if (PHP_SAPI !== 'cli') {
    http_response_code(404);
    exit;
}

require_once dirname(__DIR__) . '/core/Migrator.php';

\RetroBB\Core\Migrator::run(in_array('--seed', $argv ?? [], true));
