# Certificates

`data_hub` uses one broker certificate layout only.

All MQTT broker certificate material for EMQX lives under [`certs/production/README.md`](/ssd2/Gaian/Workspace/data_hub/certs/production/README.md):

    certs/production/
      ca/
        ca.crt
      server/
        fullchain.pem
        privkey.pem

Use [`scripts/reload_public_tls.sh`](/ssd2/Gaian/Workspace/data_hub/scripts/reload_public_tls.sh) to copy the host Certbot files for `mqtt.<domain>` into that layout and restart EMQX.

The Hub API certificate is not stored here. Host Nginx reads the Hub certificate directly from the Certbot live path on the host.
