# AWS EC2 Primary Deployment

This guide documents the primary production deployment target for `data_hub`.
It keeps the current application architecture intact and moves the existing stack onto one hardened AWS EC2 host.

## Supported Architecture

The first AWS production target is intentionally simple:

- one Ubuntu EC2 instance
- host Nginx on `443` for `https://hub.<domain>`
- EMQX direct on `8883` for `mqtt.<domain>`
- `data_hub`, EMQX, and InfluxDB run as the existing Docker Compose stack
- no ALB, NLB, ECS, clustered EMQX, or database redesign in this step

This means the public network surfaces stay:

- `https://hub.<domain>`
- `mqtt.<domain>:8883`

And the internal-only surfaces stay:

- `127.0.0.1:8000`
- `127.0.0.1:18083`
- `127.0.0.1:8086`

## AWS Resources

Create these resources:

- one VPC with internet connectivity
- one public subnet for the EC2 instance
- one Ubuntu LTS EC2 instance
- one Elastic IP attached to that instance
- one Security Group for the instance
- one IAM role attached to the instance
- two Route 53 `A` records:
  - `hub.<domain>` -> Elastic IP
  - `mqtt.<domain>` -> Elastic IP

For the first production target, do not add ALB, NLB, ECS, or RDS-style replacements.

## Instance IAM Role

Attach an instance role with:

- `AmazonSSMManagedInstanceCore`
- `CloudWatchAgentServerPolicy` only if you want host metrics or logs in CloudWatch

Add an inline Route 53 policy for Certbot DNS-01 validation:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "route53:ListHostedZones",
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": "route53:GetChange",
      "Resource": "arn:aws:route53:::change/*"
    },
    {
      "Effect": "Allow",
      "Action": "route53:ChangeResourceRecordSets",
      "Resource": "arn:aws:route53:::hostedzone/YOUR_HOSTED_ZONE_ID"
    }
  ]
}
```

Use the instance role for Certbot on EC2.
Do not put long-lived AWS access keys in `~/.aws/credentials` on this host unless you are using this doc as a fallback outside AWS.

## Security Group

Inbound rules:

- allow `443/tcp` from `0.0.0.0/0`
- allow `8883/tcp` from `0.0.0.0/0`

Do not allow inbound:

- `22/tcp`
- `8000/tcp`
- `18083/tcp`
- `8086/tcp`

Operator access is through AWS Systems Manager Session Manager, not public SSH.

Start an operator session with:

```bash
aws ssm start-session --target <instance-id>
```

## Host Preparation

On the EC2 host:

1. Install Docker and Docker Compose support.
2. Install Nginx, Python, and the Certbot virtualenv tooling:

   ```bash
   sudo apt update
   sudo apt install -y docker.io docker-compose-plugin nginx python3 python3-venv
   sudo systemctl enable --now docker nginx
   sudo usermod -aG docker "$USER"
   ```

3. Clone `data_hub` to the canonical host path:

   ```bash
   sudo mkdir -p /srv
   sudo chown "$USER":"$USER" /srv
   cd /srv
   git clone <repo-url> data_hub
   cd /srv/data_hub
   ```

4. Create `.env` from [`.env.example`](/ssd2/Gaian/Workspace/data_hub/.env.example):

   ```bash
   cp .env.example .env
   ```

5. Fill at least:
   - `DATA_HUB_PUBLIC_API_URL=https://hub.<domain>`
   - `DATA_HUB_MQTT_HOST=mqtt.<domain>`
   - `DATA_HUB_ADMIN_TOKEN`
   - `DATA_HUB_SITE_CREDENTIAL_SECRET`
   - `DATA_HUB_MQTT_PASSWORD`
   - `DATA_HUB_EMQX_API_PASSWORD`
   - `DATA_HUB_EMQX_NODE_COOKIE`
   - `DATA_HUB_INFLUX_TOKEN`
   - `DATA_HUB_INFLUX_ADMIN_PASSWORD`

Keep `DATA_HUB_SITE_CREDENTIAL_SECRET` stable once sites are enrolled.

## Public TLS On EC2

Use the same host-level Nginx + Certbot Route 53 model as the current stack.

Install Certbot in a dedicated virtualenv:

```bash
sudo mkdir -p /opt/certbot-route53
sudo chown "$USER":"$USER" /opt/certbot-route53
python3 -m venv /opt/certbot-route53
/opt/certbot-route53/bin/pip install --upgrade pip
/opt/certbot-route53/bin/pip install certbot certbot-dns-route53
```

Issue the Hub certificate:

```bash
sudo /opt/certbot-route53/bin/certbot certonly --dns-route53 -d hub.<domain>
```

Issue the MQTT certificate:

```bash
sudo /opt/certbot-route53/bin/certbot certonly --dns-route53 -d mqtt.<domain>
```

Install the repo Nginx templates:

- [`config/nginx/hub.public-http.conf.example`](/ssd2/Gaian/Workspace/data_hub/config/nginx/hub.public-http.conf.example)
- [`config/nginx/hub.public.conf.example`](/ssd2/Gaian/Workspace/data_hub/config/nginx/hub.public.conf.example)

Point them at:

- `/etc/letsencrypt/live/hub.<domain>/fullchain.pem`
- `/etc/letsencrypt/live/hub.<domain>/privkey.pem`

Then validate and reload Nginx:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

Install the broker certificate into the repo-mounted EMQX path:

```bash
sudo /srv/data_hub/scripts/reload_public_tls.sh /etc/letsencrypt/live/mqtt.<domain>
```

Create a Certbot deploy hook for automatic MQTT certificate rotation:

```bash
sudo tee /etc/letsencrypt/renewal-hooks/deploy/data_hub_public_tls.sh >/dev/null <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
/srv/data_hub/scripts/reload_public_tls.sh /etc/letsencrypt/live/mqtt.<domain>
EOF
sudo chmod 0755 /etc/letsencrypt/renewal-hooks/deploy/data_hub_public_tls.sh
sudo /opt/certbot-route53/bin/certbot renew --dry-run
```

## Start The Stack

```bash
cd /srv/data_hub
docker compose up -d --build
```

Verify local health on the instance:

```bash
curl -sS http://127.0.0.1:8000/health
```

Verify public health externally:

```bash
curl -fsS https://hub.<domain>/health
openssl s_client -connect mqtt.<domain>:8883 -servername mqtt.<domain> </dev/null
```

Then complete one real Home Assistant managed enrollment.

## Persistence And Backups

For this first AWS target, keep the current Docker volume model unchanged.
That means the persistence boundary is the EC2 instance EBS storage that backs:

- `data-hub-data`
- `emqx-data`
- `influxdb-data`

Expectations:

- use encrypted EBS storage
- snapshots are not automatic unless you configure them
- configure daily snapshots with AWS Backup or Data Lifecycle Manager
- rehearse restoring the instance and its volumes before treating the deployment as production

For this first step, do not redesign the storage layer.
Keep InfluxDB on the EC2 host and use snapshots as the backup boundary.

## Validation Checklist

Confirm all of the following:

- `https://hub.<domain>/health` succeeds with a valid certificate
- `mqtt.<domain>:8883` succeeds with TLS hostname verification
- Home Assistant managed enrollment succeeds
- telemetry persists in InfluxDB
- `8000`, `18083`, and `8086` are not publicly reachable
- no public SSH access exists
- operator access works through SSM
- certificate renewal and the MQTT deploy hook work
- snapshot and restore steps are documented and rehearsed

## Relationship To Local Self-Hosting

AWS EC2 is the primary production target.
The local self-hosted deployment remains supported as a secondary path for development, lab use, or non-production self-hosting.
