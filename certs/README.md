# Certificates

`data_hub` uses one broker certificate layout only.

All MQTT broker certificate material for EMQX lives in this directory:

    certs/
      fullchain.pem
      privkey.pem

- `fullchain.pem` is the public certificate chain for `mqtt.<domain>`.
- `privkey.pem` is the matching private key.
- [`scripts/reload_public_tls.sh`](/ssd2/Gaian/Workspace/data_hub/scripts/reload_public_tls.sh) copies the host Certbot files for `mqtt.<domain>` into this directory and restarts EMQX.

The Hub API certificate is not stored here. Host Nginx reads the Hub certificate directly from the Certbot live path on the host.
