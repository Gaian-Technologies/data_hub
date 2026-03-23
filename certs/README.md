# Certificates

This directory intentionally keeps generated certificates out of git.

For managed or community use, the hub should expose EMQX with a publicly trusted
server certificate so Home Assistant users do not need custom CA files.

For local development and self-hosted testing, use this command:

    python3 ../scripts/generate_dev_certs.py mqtt.example.com

The generated layout is:

    certs/generated/
      ca/
        ca.crt
        ca.key
      server/
        server.crt
        server.key

The generated server certificate always includes SANs for localhost, emqx, and
127.0.0.1, plus the primary DNS name you pass on the command line.

For production, replace the generated material with certificates issued by your
real public or internal PKI.
