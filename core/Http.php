<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * Outbound HTTP for operator-initiated fetches (plugin catalogs, issue #214;
 * zip downloads reuse it). One narrow door: the URL rule, a time limit, a body
 * cap, and redirects that must pass the same URL rule. It follows the board's
 * existing fetch approach (stream wrapper first, cURL as fallback) and adds no
 * dependency. Nothing here runs in the background: callers fetch only on a
 * super administrator's action.
 *
 * Config (config.php, both default off):
 *   outbound_http_disabled      true = the host never makes outbound calls
 *   catalog_allow_http_private  TEST-ONLY and security-weakening: also accept
 *                               http:// to localhost or a private/loopback IP
 *                               literal (an SSRF door to the host's own
 *                               network). Exists for the test board's local
 *                               fixture server; never set on a real board.
 *                               plugincheck proves it is refused when unset.
 */
final class Http
{
    private const MAX_REDIRECTS = 3;
    /** Internal marker from the transports: no response at all (not shown to users). */
    private const UNREACHED = 'could not be reached';

    /** Whether a URL may be fetched: https, a host, no credentials, no spaces. */
    public static function allowedUrl(string $url): bool
    {
        if ($url === '' || strlen($url) > 500 || preg_match('/[\s\x00-\x1f]/', $url)) {
            return false;
        }
        $parts = parse_url($url);
        if ($parts === false || empty($parts['scheme']) || empty($parts['host']) || isset($parts['user']) || isset($parts['pass'])) {
            return false;
        }
        if (filter_var($url, FILTER_VALIDATE_URL) === false) {
            return false;
        }
        $scheme = strtolower($parts['scheme']);
        if ($scheme === 'https') {
            return true;
        }
        return $scheme === 'http' && config_value('catalog_allow_http_private', false) === true
            && self::privateHost((string) $parts['host']);
    }

    private static function privateHost(string $host): bool
    {
        if (strtolower($host) === 'localhost') {
            return true;
        }
        if (filter_var($host, FILTER_VALIDATE_IP) === false) {
            return false;
        }
        return filter_var($host, FILTER_VALIDATE_IP, FILTER_FLAG_NO_PRIV_RANGE | FILTER_FLAG_NO_RES_RANGE) === false;
    }

    /** Reason outbound HTTP cannot be used on this host, or '' when it can. */
    public static function unavailableReason(): string
    {
        if (config_value('outbound_http_disabled', false) === true) {
            return 'Outbound HTTP is turned off in this board\'s configuration.';
        }
        if (self::streamUsable() || function_exists('curl_init')) {
            return '';
        }
        return 'This host has neither allow_url_fopen with the https wrapper nor the cURL extension.';
    }

    private static function streamUsable(): bool
    {
        return (bool) ini_get('allow_url_fopen') && in_array('https', stream_get_wrappers(), true);
    }

    /**
     * GET a URL.
     * @return array{ok:bool,status:int,body:string,error:string}
     *   ok is true only for HTTP 200 with a body within $maxBytes; error is
     *   plain language for the operator when it is not.
     */
    public static function get(string $url, int $maxBytes, int $timeout = 8): array
    {
        $fail = static fn(string $error, int $status = 0): array => ['ok' => false, 'status' => $status, 'body' => '', 'error' => $error];
        $reason = self::unavailableReason();
        if ($reason !== '') {
            return $fail($reason);
        }
        $deadline = time() + $timeout + 2;
        for ($hop = 0; $hop <= self::MAX_REDIRECTS; $hop++) {
            if (!self::allowedUrl($url)) {
                return $fail($hop === 0 ? 'The address must be an https:// URL.' : 'Refused a redirect to an address that is not HTTPS.');
            }
            $r = self::once($url, $maxBytes, $timeout, $deadline);
            if ($r['error'] !== '') {
                return $fail($r['error'], $r['status']);
            }
            if ($r['status'] >= 300 && $r['status'] < 400 && $r['location'] !== '') {
                $url = self::resolve($url, $r['location']);
                continue;
            }
            if ($r['status'] !== 200) {
                return $fail('The server answered HTTP ' . $r['status'] . '.', $r['status']);
            }
            return ['ok' => true, 'status' => 200, 'body' => $r['body'], 'error' => ''];
        }
        return $fail('Too many redirects.');
    }

    private static function resolve(string $base, string $location): string
    {
        if (preg_match('#^[a-z][a-z0-9+.-]*:#i', $location)) {
            return $location;
        }
        $p = parse_url($base);
        $origin = ($p['scheme'] ?? 'https') . '://' . ($p['host'] ?? '') . (isset($p['port']) ? ':' . $p['port'] : '');
        if (str_starts_with($location, '/')) {
            return $origin . $location;
        }
        return $origin . rtrim(dirname($p['path'] ?? '/'), '/') . '/' . $location;
    }

    /** @return array{status:int,body:string,location:string,error:string} */
    private static function once(string $url, int $maxBytes, int $timeout, int $deadline): array
    {
        $r = ['status' => 0, 'body' => '', 'location' => '', 'error' => ''];
        if (self::streamUsable()) {
            $r = self::viaStream($url, $maxBytes, $timeout, $deadline);
        }
        if ($r['status'] === 0 && $r['error'] === self::UNREACHED && function_exists('curl_init')) {
            $r = self::viaCurl($url, $maxBytes, $timeout);
        }
        if ($r['error'] === self::UNREACHED) {
            error_log('RetroBB outbound fetch failed: ' . $url);
            $r['error'] = 'The server could not be reached.';
        }
        return $r;
    }

    /** @return array{status:int,body:string,location:string,error:string} */
    private static function viaStream(string $url, int $maxBytes, int $timeout, int $deadline): array
    {
        $ctx = stream_context_create([
            'http' => ['timeout' => $timeout, 'ignore_errors' => true, 'follow_location' => 0,
                'header' => "User-Agent: RetroBB\r\nAccept: application/json\r\n"],
            'ssl' => ['verify_peer' => true, 'verify_peer_name' => true],
        ]);
        $fp = @fopen($url, 'rb', false, $ctx);
        if ($fp === false) {
            $last = error_get_last();
            error_log('RetroBB outbound fetch (stream) failed: ' . ($last['message'] ?? 'unknown cause') . ' for ' . $url);
            return ['status' => 0, 'body' => '', 'location' => '', 'error' => self::UNREACHED];
        }
        stream_set_timeout($fp, $timeout);
        $status = 0;
        $location = '';
        foreach ((array) (stream_get_meta_data($fp)['wrapper_data'] ?? []) as $line) {
            if (preg_match('~^HTTP/\S+\s+(\d{3})~', (string) $line, $m)) {
                $status = (int) $m[1];
            } elseif (stripos((string) $line, 'location:') === 0) {
                $location = trim(substr((string) $line, 9));
            }
        }
        $body = '';
        while (!feof($fp)) {
            $chunk = fread($fp, 8192);
            if ($chunk === false || ($chunk === '' && stream_get_meta_data($fp)['timed_out'])) {
                fclose($fp);
                return ['status' => $status, 'body' => '', 'location' => '', 'error' => 'The server timed out.'];
            }
            $body .= $chunk;
            if (strlen($body) > $maxBytes || time() > $deadline) {
                fclose($fp);
                return ['status' => $status, 'body' => '', 'location' => '',
                    'error' => strlen($body) > $maxBytes ? 'The response is too large.' : 'The server timed out.'];
            }
        }
        fclose($fp);
        return ['status' => $status, 'body' => $body, 'location' => $location, 'error' => ''];
    }

    /** @return array{status:int,body:string,location:string,error:string} */
    private static function viaCurl(string $url, int $maxBytes, int $timeout): array
    {
        $body = '';
        $location = '';
        $tooBig = false;
        $ch = curl_init($url);
        curl_setopt_array($ch, [
            CURLOPT_FOLLOWLOCATION => false,
            CURLOPT_TIMEOUT => $timeout,
            CURLOPT_CONNECTTIMEOUT => min($timeout, 5),
            CURLOPT_USERAGENT => 'RetroBB',
            CURLOPT_HTTPHEADER => ['Accept: application/json'],
            CURLOPT_PROTOCOLS => CURLPROTO_HTTPS | CURLPROTO_HTTP,
            CURLOPT_HEADERFUNCTION => static function ($ch, string $line) use (&$location): int {
                if (stripos($line, 'location:') === 0) {
                    $location = trim(substr($line, 9));
                }
                return strlen($line);
            },
            CURLOPT_WRITEFUNCTION => static function ($ch, string $chunk) use (&$body, &$tooBig, $maxBytes): int {
                $body .= $chunk;
                if (strlen($body) > $maxBytes) {
                    $tooBig = true;
                    return 0;
                }
                return strlen($chunk);
            },
        ]);
        curl_exec($ch);
        $errno = curl_errno($ch);
        $cause = curl_error($ch);
        $status = (int) curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
        curl_close($ch);
        if ($tooBig) {
            return ['status' => $status, 'body' => '', 'location' => '', 'error' => 'The response is too large.'];
        }
        if ($errno === CURLE_OPERATION_TIMEDOUT) {
            return ['status' => $status, 'body' => '', 'location' => '', 'error' => 'The server timed out.'];
        }
        if ($errno !== 0 || $status === 0) {
            error_log('RetroBB outbound fetch (cURL) failed: errno ' . $errno . ($cause !== '' ? ' ' . $cause : '') . ' for ' . $url);
            return ['status' => 0, 'body' => '', 'location' => '', 'error' => self::UNREACHED];
        }
        return ['status' => $status, 'body' => $body, 'location' => $location, 'error' => ''];
    }
}
