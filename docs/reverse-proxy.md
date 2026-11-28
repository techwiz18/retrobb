# Running RetroBB behind a reverse proxy

RetroBB can enforce one canonical hostname: with `force_board_host` on, a
request whose `Host` does not match the host in the Board URL gets a 301 to the
Board URL. A proxy that rewrites `Host` (common when the origin listens on
`localhost`) would otherwise redirect forever, so it may be exempted with a
forwarded header that carries the public host. Listing the proxy's address in
`trusted_proxy_ips` binds that exemption to the proxy.

## Trust model

The exemption is deliberately narrow:

- The configured `trusted_proxy_header`'s **first value** must be the host in
  the Board URL (case-insensitive), or that host plus the Board URL's port
  (`board.example:8443`) when the Board URL names one. The proxy must **set**
  this header; appending to a client-supplied value forwards the attacker's.
  The header is not a shared secret: a bare presence flag
  (`X-Proxy-Secret: 1`) or any other value does not exempt the request.
- When `trusted_proxy_ips` is set, the request's **direct peer** must also be
  listed there. That is the address PHP sees as `REMOTE_ADDR` — your proxy,
  not the visitor. This is the recommended setup: a client reaching the origin
  directly cannot skip host enforcement by sending a header.
- An **empty** `trusted_proxy_ips` keeps the pre-#8 compatibility rule: the
  canonical forwarded-header value alone exempts the request, so an existing
  proxy setup keeps working after upgrading. It is weaker; listing the proxy
  binds trust to its address.
- One unparseable entry makes the **whole list** invalid: it is logged and
  ignored, so a typo fails closed instead of silently trusting everyone.
- Entries are IPv4 or IPv6 addresses, or CIDR ranges. Hostnames and IPv6 zone
  identifiers (`fe80::1%eth0`) are rejected.
- This is infrastructure trust, not board content. There is no AdminCP setting:
  changing it needs file or environment access.
- Only the direct peer is checked. RetroBB does not parse `X-Forwarded-For` or
  any forwarded chain, and it does not rewrite the client address used for
  login throttling, CAPTCHA or audit logs. Behind a CDN plus your own proxy,
  list the proxy that connects to PHP (often `127.0.0.1`), not the CDN's
  ranges.
- The dashboard warns when a forwarded header is configured but every
  `trusted_proxy_ips` entry is invalid — the list failed closed.

## Configure it

In `config.php` (the env var wins when set):

```php
'force_board_host'     => true,
'trusted_proxy_header' => 'X-Forwarded-Host',
'trusted_proxy_ips'    => '127.0.0.1, ::1',
```

Or through the matching environment variables:

```sh
RETROBB_FORCE_BOARD_HOST=1
RETROBB_PROXY_HEADER=X-Forwarded-Host
RETROBB_TRUSTED_PROXY_IPS=127.0.0.1,::1
```

`trusted_proxy_ips` takes a comma-separated list of addresses and CIDR ranges,
for example `10.0.0.0/8, 192.168.1.10, 2001:db8::/32`.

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
accepted when the Board URL names that port. If your proxy currently sends a
custom secret header, switch to `proxy_set_header X-Forwarded-Host $host;` —
a presence-only value is not trusted.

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

Before the trusted-proxy list existed, the forwarded header was honoured from
any client. Leaving `trusted_proxy_ips` empty keeps that exemption for
compatibility, so an existing proxy setup does not start redirecting after an
upgrade. Add the proxy's address (or `RETROBB_TRUSTED_PROXY_IPS`) to bind the
exemption to that address instead. Either way, the header's value must be the
Board URL's host (or host:port when the Board URL names a port); a
presence-only or shared-secret-style header no longer exempts. Most proxies
already send the public host — for nginx that is
`proxy_set_header X-Forwarded-Host $host;`. A malformed list fails closed and
redirects the proxy's requests to the Board URL — a redirect loop; the
dashboard warns about that misconfiguration.

If you see a redirect loop with a configured proxy, check:

1. `trusted_proxy_ips` contains the address PHP reports as the peer (not the
   visitor, not necessarily the CDN).
2. `trusted_proxy_header` names the header the proxy actually sends.
3. The proxy sends that header on every request it forwards, with a non-empty
   value.
