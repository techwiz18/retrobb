<?php
declare(strict_types=1);
// The oldest PHP this release runs on, and the refusal below it (#355).
// Entry points load this first, so it and they must parse on PHP 7.4:
// scripts/phpversiontest.py runs them there. No 8.x syntax here.

if (!defined('RETROBB_MIN_PHP')) {
    define('RETROBB_MIN_PHP', '8.1');
}

if (version_compare(PHP_VERSION, RETROBB_MIN_PHP, '<')) {
    $message = 'RetroBB needs PHP ' . RETROBB_MIN_PHP . ' or newer. This server is running PHP '
        . PHP_VERSION . '.';
    if (PHP_SAPI === 'cli') {
        fwrite(STDERR, $message . "\n");
        exit(1);
    }
    http_response_code(503);
    header('Content-Type: text/html; charset=utf-8');
    header('Cache-Control: no-store');
    echo '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>PHP upgrade needed</title></head>'
        . '<body><h1>PHP upgrade needed</h1><p>' . htmlspecialchars($message, ENT_QUOTES, 'UTF-8')
        . '</p><p>Ask your host to switch this site to a newer PHP version.</p></body></html>';
    exit;
}
