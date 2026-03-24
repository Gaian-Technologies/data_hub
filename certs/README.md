# Certificates

This repo now supports one certificate layout for the production-style deployment path.

The broker certificate served by EMQX lives under [`certs/production/README.md`](/ssd2/Gaian/Workspace/data_hub/certs/production/README.md):

    certs/production/
      ca/
        ca.crt
      server/
        fullchain.pem
        privkey.pem

Notes:

- `server/fullchain.pem` is the public certificate chain for `mqtt.<domain>`.
- `server/privkey.pem` is the matching private key.
- `ca/ca.crt` may be left empty for the current one-way TLS listener configuration.
- the repo-provided [`scripts/reload_public_tls.sh`](/ssd2/Gaian/Workspace/data_hub/scripts/reload_public_tls.sh) helper copies the current Certbot broker certificate into this layout and restarts EMQX.
- the Hub API certificate is not stored here; host Nginx reads that certificate directly from the Certbot live path.
