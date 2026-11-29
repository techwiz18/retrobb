# Running RetroBB behind a reverse proxy

RetroBB can enforce one canonical hostname: with `force_board_host` on, a
request whose `Host` does not match the host in the Board URL gets a 301 to the
Board URL. A proxy that rewrites `Host` (common when the origin listens on
`localhost`) would otherwise redirect forever, so it may be exempted with a
forwarded header that carries the public host — but only when the proxy proves
it is a proxy.

## Trust model

The exemption is deliberately narrow:

- The configured `trusted_proxy_header`'s **first value** must be the host in
  the Board URL (case-insensitive), or that host plus the Board URL's port
  (`board.example:8443`) when the Board URL names one. The proxy must **set**
  this header; appending to a client-supplied value forwards the attacker's.
- The request must then prove it came from the proxy, by either:
  - **IP allowlist:** the direct peer is listed in `trusted_proxy_ips`. That is
    the address PHP sees as `REMOTE_ADDR` — your proxy, not the visitor. An
    empty list trusts nobody. One unparseable entry makes the **whole list**
    invalid: it is logged and ignored, so a typo fails closed. This is the
    recommended mode when the proxy has a stable address.
  - **Proxy credential:** `trusted_proxy_secret` is set and the request's
    `trusted_proxy_secret_header` value matches it exactly (`hash_equals()`).
    This is the recommended mode when the proxy's source address is shared or
    changes, for example a Cloudflare Worker. When a secret is configured it
    is required; a bad or missing credential fails closed instead of falling
    back to the IP list.
- Entries are IPv4 or IPv6 addresses, or CIDR ranges. Hostnames and IPv6 zone
  identifiers (`fe80::1%eth0`) are rejected.
- The header is not a shared secret on its own: a bare presence flag such as
  `X-Hub-Worker: 1` does not exempt the request. It must name the Board URL
  host **and** pass one of the trust checks above.
- This is infrastructure trust, not board content. There is no AdminCP setting:
  changing it needs file or environment access.
- Only the direct peer is checked. RetroBB does not parse `X-Forwarded-For` or
  any forwarded chain, and it does not rewrite the client address used for
  login throttling, CAPTCHA or audit logs. Behind a CDN plus your own proxy,
  list the proxy that connects to PHP (often `127.0.0.1`), not the CDN's
  ranges.
- The dashboard warns when a forwarded header is configured but no usable
  trust method is set.

### Temporary legacy mode

`trust_legacy_proxy_header` exists for **one release only**. When it is on and
no credential is configured, a canonical forwarded-header value exempts the
request even with an empty `trusted_proxy_ips`. It is an explicit opt-in,
defaults off, does not enable forwarded-protocol detection, and must be removed
after the proxy is migrated to an allowlist or credential.

## Configure it

In `config.php` (an environment variable wins when set).

**Allowlist mode:**

```php
'force_board_host'     => true,
'trusted_proxy_header' => 'X-Forwarded-Host',
'trusted_proxy_ips'    => '127.0.0.1, ::1',
```

```sh
RETROBB_FORCE_BOARD_HOST=1
RETROBB_PROXY_HEADER=X-Forwarded-Host
RETROBB_TRUSTED_PROXY_IPS=127.0.0.1,::1
```

`trusted_proxy_ips` takes a comma-separated list of addresses and CIDR ranges,
for example `10.0.0.0/8, 192.168.1.10, 2001:db8::/32`.

**Credential mode:**

```php
'force_board_host'              => true,
'trusted_proxy_header'          => 'X-Forwarded-Host',
'trusted_proxy_ips'             => '',
'trusted_proxy_secret'          => '<high-entropy secret>',
'trusted_proxy_secret_header'   => 'X-Proxy-Secret',
```

```sh
RETROBB_FORCE_BOARD_HOST=1
RETROBB_PROXY_HEADER=X-Forwarded-Host
RETROBB_PROXY_SECRET=<high-entropy secret>
RETROBB_PROXY_SECRET_HEADER=X-Proxy-Secret
```

Generate the secret on the server, for example:

```sh
php -r 'echo bin2hex(random_bytes(32)), PHP_EOL;'
```

The proxy sends the same value in `X-Proxy-Secret` (or your chosen header) on
every origin request. Do not reuse a password, and do not let the value into
logs or client-side code.

## Worked nginx example

If nginx preserves the public `Host` (`proxy_set_header Host $host;`), the app
sees the canonical host and the exemption is not needed. The configuration
below covers the other common case: the origin listens on loopback and nginx
forwards its own host, so RetroBB must be told the public hostname.

```nginx
server {
    listen 443 ssl;
    server_name board.example;          # must match the Board URL's host
    # ssl_certificate / ssl_certificate_key ...

    location / {
        proxy_pass http://127.0.0.1:8080;        # where RetroBB serves
        proxy_set_header Host $proxy_host;       # origin host, not public
        proxy_set_header X-Forwarded-Host $host; # public host for RetroBB
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

With `board_url = https://board.example`, `force_board_host = true`,
`trusted_proxy_header = 'X-Forwarded-Host'` and
`trusted_proxy_ips = '127.0.0.1'`, the request is served even though the
origin's `Host` is `127.0.0.1:8080`. A direct request to the origin with a
forged `X-Forwarded-Host` still gets the 301, because its peer is not trusted.

The header must carry the public hostname. nginx's `$host` drops a non-default
port, so it matches either way; `$http_host` sends `host:port`, which is
accepted when the Board URL names that port.

If nginx and PHP run in separate containers, use the address PHP sees for the
nginx container, not `127.0.0.1`.

**nginx with `fastcgi_pass` (PHP-FPM)** is different: nginx normally puts the
visitor's address into FastCGI's `REMOTE_ADDR` parameter, so PHP never sees
nginx as its peer and there is no proxy address for this list to match. In
that layout, preserve the public host with `proxy_set_header Host $host;` (or
`fastcgi_param HTTP_HOST $host;`) and leave host enforcement to the matching
Board URL. This exemption is for deployments where PHP's direct peer really is
the proxy — a separate front proxy or `proxy_pass` to a web server.

## Upgrading from a setup that trusted the header unconditionally

Before the trusted-proxy allowlist existed, the forwarded header was honoured
from any client. That is no longer the default:

1. If the proxy has a stable address, add it to `trusted_proxy_ips`.
2. If it does not, set `trusted_proxy_secret` + `trusted_proxy_secret_header`
   and update the proxy to send the credential.
3. If you need time to migrate, set `trust_legacy_proxy_header => true` for one
   release. Remove it as soon as the proxy uses an allowlist or credential.

Either way, the forwarded header's value must be the Board URL's host (or
`host:port` when the Board URL names a port). A presence-only or custom
shared-secret header is not enough by itself.

If you see a redirect loop with a configured proxy, check:

1. `trusted_proxy_ips` contains the address PHP reports as the peer (not the
   visitor, not necessarily the CDN), or `trusted_proxy_secret_header` carries
   a value that exactly matches `trusted_proxy_secret`.
2. `trusted_proxy_header` names the header the proxy sends for the public host.
3. The proxy sends that header on every request it forwards, with a non-empty
   value.

See [ops/proxy-cutover.md](ops/proxy-cutover.md) for the Cloudflare Worker
migration used by the live board.
