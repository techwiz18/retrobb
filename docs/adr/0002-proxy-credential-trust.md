# Trust a reverse proxy by credential, not a bare header

RetroBB exempts a reverse proxy from its canonical-host 301 only when the
request's forwarded host matches the Board URL and the proxy proves its
identity. The proof is either a direct peer in `trusted_proxy_ips` or a
high-entropy credential in a configured header compared with `hash_equals()`.
An empty allowlist trusts nobody; the old header-only behaviour is available
only behind a temporary, explicit `trust_legacy_proxy_header` flag.

The live board sits behind a Cloudflare Worker, whose origin peer is a shared
Cloudflare edge address, so an IP allowlist is neither stable nor selective. A
proxy credential proves the Worker without maintaining CDN ranges. A signed
HMAC and a Cloudflare Tunnel were considered; the credential is simpler and
adequate for a host-enforcement exemption, while the tunnel remains a larger
infrastructure change. A presence marker such as `X-Hub-Worker: 1` was
rejected because any client that reaches the origin can replay it.
