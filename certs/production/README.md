# Production Broker Certificates

This directory is the stable bind-mounted location for the public MQTT broker
certificate used by EMQX.

Expected layout:

    certs/production/
      ca/
        ca.crt
      server/
        fullchain.pem
        privkey.pem

Notes:

- `server/fullchain.pem` should contain the full certificate chain for
  `mqtt.<your-domain>`.
- `server/privkey.pem` should contain the corresponding private key.
- `ca/ca.crt` may be left as an empty file when using one-way TLS with
  `verify_none`. If your policy requires a CA bundle here, replace it.
- The repo-provided `scripts/reload_public_tls.sh` script copies the latest
  MQTT cert files into this directory and restarts EMQX.
- Do not store the Hub API certificate here. Nginx should read the Hub cert
  directly from the Certbot live path on the host.
