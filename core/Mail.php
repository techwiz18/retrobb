<?php
declare(strict_types=1);

namespace RetroBB\Core;

/** Outgoing mail. Plain PHP mail(); shared hosts vary. */
class Mail
{
    public static function from(): string
    {
        $cfg = trim(setting('mail_from', ''));
        if ($cfg !== '' && filter_var($cfg, FILTER_VALIDATE_EMAIL)) {
            return $cfg;
        }
        // Never derive the sender domain from the request Host (H1): only the
        // configured board_url may supply it.
        $host = (string) (parse_url(setting('board_url', ''), PHP_URL_HOST) ?: '');
        $host = preg_replace('/:\d+$/', '', $host);
        if ($host !== '' && !str_contains($host, ' ')) {
            return 'noreply@' . $host;
        }
        return 'noreply@localhost';
    }

    /**
     * $body is always the plain text. With $html the mail carries both, and the
     * reader's mail program picks; without it the mail is plain text only.
     */
    public static function send(string $to, string $subject, string $body, ?string $html = null): bool
    {
        $to = trim($to);
        if (!filter_var($to, FILTER_VALIDATE_EMAIL)) {
            return false;
        }
        $subject = mb_substr(str_replace(["\r", "\n"], '', $subject), 0, 120);
        $headers = 'From: ' . self::from() . "\r\n";
        $message = $body;
        if ($html === null) {
            $headers .= 'Content-Type: text/plain; charset=UTF-8';
        } else {
            $boundary = 'retrobb-' . bin2hex(random_bytes(16));
            $headers .= "MIME-Version: 1.0\r\nContent-Type: multipart/alternative; boundary=\"$boundary\"";
            $message = '';
            // Last is best: clients show the last part they can. Base64 keeps
            // long lines and links from being re-wrapped on the way.
            foreach (['text/plain' => $body, 'text/html' => $html] as $type => $part) {
                $message .= "--$boundary\r\nContent-Type: $type; charset=UTF-8\r\nContent-Transfer-Encoding: base64\r\n\r\n"
                    . chunk_split(base64_encode($part));
            }
            $message .= "--$boundary--\r\n";
        }
        $ok = @mail($to, $subject, $message, $headers);
        if (!$ok) {
            error_log('RetroBB mail failed to ' . $to . ' subj ' . $subject);
        }
        // Local testing only: when storage/dev-mail.php exists, mirror every
        // mail to storage/mail.log. Both live under storage/, which is
        // gitignored AND export-ignored from release zips — this path cannot
        // ship to a live build (no flag file, no logging, ever).
        if (is_file(dirname(__DIR__) . '/storage/dev-mail.php')) {
            @file_put_contents(
                dirname(__DIR__) . '/storage/mail.log',
                date('Y-m-d H:i:s') . " TO $to SUBJ $subject\n$body\n" . ($html === null ? '' : "[html]\n$html\n") . "---\n",
                FILE_APPEND
            );
        }
        return $ok;
    }

    /**
     * Send one formatted mail: HTML plus the same content as plain text, both
     * built from $m so they cannot drift apart. Every value is plain text.
     *
     * @param array{heading: string, intro: string, footer?: list<string>, sections?: list<array{
     *     title?: string, text?: string, strong?: string, code?: string,
     *     link?: string, button?: string, danger?: bool}>} $m
     */
    public static function sendMessage(string $to, string $subject, array $m): bool
    {
        return self::send($to, $subject, self::text($m), self::html($m));
    }

    /** The plain-text version of a message. */
    public static function text(array $m): string
    {
        $out = [$m['intro']];
        foreach ($m['sections'] ?? [] as $s) {
            $out[] = mb_strtoupper($s['title'] ?? '');
            $out[] = trim(($s['text'] ?? '') . ' ' . ($s['strong'] ?? ''));
            $out[] = $s['code'] ?? '';
            $out[] = $s['link'] ?? '';
        }
        return implode("\n\n", array_filter([...$out, ...($m['footer'] ?? [])], fn(string $p): bool => $p !== ''));
    }

    /** The HTML version, or null when it cannot be rendered: the mail then goes out as plain text. */
    public static function html(array $m): ?string
    {
        ob_start();
        try {
            View::render('mail/message', ['m' => $m], null);
            return (string) ob_get_contents();
        } catch (\Throwable $t) {
            error_log('RetroBB mail: HTML version not rendered: ' . $t->getMessage());
            return null;
        } finally {
            ob_end_clean();
        }
    }

    /** '' when board_url is unset — callers must not send the reset mail. */
    public static function resetLink(string $token): string
    {
        return canonical_absolute_url('/reset-password?token=' . $token);
    }

    /** '' when board_url is unset — callers must not send the activation mail. */
    public static function verifyLink(string $token): string
    {
        return canonical_absolute_url('/verify-email?token=' . $token);
    }

    /** '' when board_url is unset — callers must not send the cancel mail. */
    public static function cancelErasureLink(string $token): string
    {
        return canonical_absolute_url('/erase-account/cancel?token=' . $token);
    }

    /** The "Erase my account now" link; '' when board_url is unset. */
    public static function eraseNowLink(string $token): string
    {
        return canonical_absolute_url('/erase-account/now?token=' . $token);
    }
}
