# Cut over the live proxy to a credential

The live board is served through a Cloudflare Worker at `techwiz.dad/forum/`.
The Worker used to send only a presence marker (`X-Hub-Worker: 1`), which is
not a trust proof. This runbook moves it to a proxy credential without a
redirect loop.

The Worker source is in `techwiz18/techwiz-dad-hub` at
`workers/forum-proxy.js`. The origin is the cPanel install at
`forum.techwiz.dad` with `base_path = '/forum'`.

## 1. Generate and store the secret

On a trusted machine:

```sh
php -r 'echo bin2hex(random_bytes(32)), PHP_EOL;'
```

Store it as a Worker secret, not in the repository:

```sh
wrangler secret put HUB_PROXY_SECRET --name hub-forum-proxy
```

## 2. Update the Worker

The Worker must send the public host and the credential on every origin
request, overwriting anything the client sent:

```js
async fetch(req, env) {
  // ...existing path mapping...
  const fwdHeaders = new Headers(req.headers);
  fwdHeaders.set('X-Forwarded-Host', url.hostname); // public host: techwiz.dad
  fwdHeaders.set('X-Forwarded-Proto', 'https');
  fwdHeaders.set('X-Hub-Worker', env.HUB_PROXY_SECRET);
  // ...fetch unchanged...
}
```

Deploy with the existing wrangler command. The Worker keeps the origin `Host`
as it does today; `X-Forwarded-Host` is what RetroBB compares with the Board
URL.

## 3. Update `config.php` on the origin

The old two lines become four:

```php
'base_path'                    => '/forum',
'force_board_host'             => true,
'trusted_proxy_header'         => 'X-Forwarded-Host',
'trusted_proxy_secret'         => '<same secret as HUB_PROXY_SECRET>',
'trusted_proxy_secret_header'  => 'X-Hub-Worker',
```

Leave `trusted_proxy_ips` empty. Do not set `trust_legacy_proxy_header`.

## 4. Deploy order and verification

The Worker can be deployed before the origin; the currently deployed board
still honours the old marker, so there is no outage window.

1. Deploy the Worker change.
2. Deploy the RetroBB release that supports proxy credentials.
3. Edit `config.php`, then load the board through `https://techwiz.dad/forum/`.
4. Confirm a direct request to the origin with a forged
   `X-Forwarded-Host: techwiz.dad` still gets the 301, because it has no valid
   credential.
5. Confirm login, a topic, the skin switcher and `/sitemap.xml`.
6. Check the AdminCP dashboard has no proxy warning.

## Rollback

If the credential path is not working, keep the updated Worker (it must still
send `X-Forwarded-Host: techwiz.dad`) and temporarily use the canonical-host
fallback:

```php
'trusted_proxy_header'      => 'X-Forwarded-Host',
'trusted_proxy_secret'      => '',
'trusted_proxy_secret_header' => '',
'trust_legacy_proxy_header' => true,
```

Do not point `trusted_proxy_header` back at `X-Hub-Worker`: its secret value is
not the Board URL host, so it cannot satisfy the canonical-host check. The
legacy flag is a one-release escape hatch; fix the credential and remove it.
