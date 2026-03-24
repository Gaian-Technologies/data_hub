# Certificates

This directory intentionally keeps runtime certificate material out of git.

There are now two distinct layouts:

- `certs/generated/` for development and local/Tailscale testing
- `certs/production/` for the public/self-hosted deployment path

`certs/generated/` is dev-only. The development certificate generator deletes
and recreates that directory every time it runs.

For local development and self-hosted testing with a private CA, use:

    python3 ../scripts/generate_dev_certs.py mqtt.example.com

The generated layout is:

    certs/generated/
      ca/
        ca.crt
        ca.key
      server/
        server.crt
        server.key

The generated server certificate always includes SANs for localhost, emqx,
and 127.0.0.1, plus the primary DNS name or IP you pass on the command line.

For public deployment, do not place your real broker certificate under
`certs/generated/`.

Instead, use the stable layout documented in
[`certs/production/README.md`](/ssd2/Gaian/Workspace/data_hub/certs/production/README.md)
and the sync/reload workflow documented in
[`docs/host-nginx-certbot-route53.md`](/ssd2/Gaian/Workspace/data_hub/docs/host-nginx-certbot-route53.md).
