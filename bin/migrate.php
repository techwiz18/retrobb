<?php
declare(strict_types=1);
// RetroBB migrator (MySQL 8+ / MariaDB 10.6+). Usage:
//   php bin/migrate.php            (migrate only)
//   php bin/migrate.php --seed     (migrate + demo seed)
//
// Thin CLI wrapper around RetroBB\Core\Migrator.
$root = dirname(__DIR__);
// Before anything that needs the required PHP to parse (#355).
require $root . '/core/php-version.php';
require_once $root . '/core/Bootstrap.php';
\RetroBB\Core\Bootstrap::cli($root);

\RetroBB\Core\Migrator::run(in_array('--seed', $argv ?? [], true));
