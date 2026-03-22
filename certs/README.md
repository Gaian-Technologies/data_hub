# Certificates

This directory intentionally keeps generated certificates out of git.

Use `../scripts/generate-dev-certs.sh` to create a local development CA, an EMQX
server certificate, and client certificates for `data_hub` plus one or more
Home Assistant site IDs.

The generated layout is:

```text
certs/generated/
  ca/
    ca.crt
    ca.key
  server/
    server.crt
    server.key
  clients/
    data_hub/
      client.crt
      client.key
    <site_id>/
      client.crt
      client.key
```

For production, replace the generated material with certificates issued by your
real internal or public PKI and keep the client certificate CN equal to the
site ID configured in Home Assistant.
