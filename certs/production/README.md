# Production Broker Certificates

This directory is the bind-mounted location for the public MQTT broker certificate used by EMQX.

Expected layout:

    certs/production/
      ca/
        ca.crt
      server/
        fullchain.pem
        privkey.pem

Notes:

- `server/fullchain.pem` contains the full certificate chain for
  `mqtt.<your-domain>`.
- `server/privkey.pem` contains the corresponding private key.
- `ca/ca.crt` is an intentionally empty placeholder file in the supported deployment. The broker uses server-authenticated TLS only and does not require a client CA bundle for this workflow.
- The repo-provided `scripts/reload_public_tls.sh` script copies the MQTT
  cert files from the host Certbot live path into this directory and restarts
  EMQX.
- Do not store the Hub API certificate here. Nginx reads the Hub certificate directly from the Certbot live path on the host.
