# AWS EC2 Primary Deployment

This guide documents the supported primary production deployment target for the
system on AWS.

The first AWS production target keeps the application architecture intact and
moves the existing stack onto one hardened EC2 host.

## Supported Architecture

The supported public shape is:

- `https://example.com` for the landing page, quick setup page, enrollment
  portal, Home Assistant enrollment API, and health check
- `mqtt.example.com:8883` for MQTT over TLS

The supported internal-only shape is:

- `127.0.0.1:8000` for `data_hub`
- `127.0.0.1:8100` for `enrollment_portal`
- `127.0.0.1:18083` for the EMQX dashboard and management API
- `127.0.0.1:8086` for InfluxDB

The first AWS production target is intentionally simple:

- one Ubuntu EC2 instance
- one host Nginx instance on `443`
- `data_hub`, `enrollment_portal`, EMQX, and InfluxDB running locally on that
  host
- static website files served directly by the host Nginx instance
- no ALB, NLB, ECS, clustered EMQX, or database redesign in this step

## AWS Resources

Provision these AWS resources:

- one VPC with internet connectivity
- one public subnet for the EC2 instance
- one Ubuntu LTS EC2 instance
- one Elastic IP attached to that instance
- one Security Group for the instance
- one IAM role attached to the instance
- one encrypted EBS root volume
- one separate encrypted gp3 EBS data volume for Docker persistence
- two Route 53 `A` records:
  - `example.com` -> Elastic IP
  - `mqtt.example.com` -> Elastic IP

The recommended way to provision this is the Python CDK project in
[`/ssd2/Gaian/Workspace/infra/aws_cdk`](/ssd2/Gaian/Workspace/infra/aws_cdk).

After the first host rollout, the supported update workflow is the deploy script
set in [`/ssd2/Gaian/Workspace/infra`](/ssd2/Gaian/Workspace/infra). Those
scripts publish versioned artifacts to the deploy bucket, tell the host to
install them through SSM, restart the affected service, and run the local health
checks.

## Instance IAM Role

Attach an instance role with:

- `AmazonSSMManagedInstanceCore`
- `CloudWatchAgentServerPolicy` only if you want host metrics or logs in
  CloudWatch
- the SES send policy created by
  [`EnrollmentPortalEmailStack`](/ssd2/Gaian/Workspace/infra/aws_cdk/stacks/enrollment_portal_email_stack.py)
  so the portal can send verification emails through SES

Add a Route 53 policy for Certbot DNS-01 validation:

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

Use the instance role for Certbot and SES.
Do not store long-lived AWS access keys on the production EC2 host.

## Security Group

Inbound rules:

- allow `443/tcp` from `0.0.0.0/0`
- allow `8883/tcp` from `0.0.0.0/0`

Do not allow inbound:

- `22/tcp`
- `8000/tcp`
- `8100/tcp`
- `18083/tcp`
- `8086/tcp`

Operator access is through AWS Systems Manager Session Manager, not public SSH.

Start an operator session with:

```bash
aws ssm start-session --target <instance-id>
```

## Host Preparation

On the EC2 host:

1. Install Docker, the Docker Compose plugin, Nginx, Python, and git:

   ```bash
   sudo apt update
   sudo apt install -y docker.io docker-compose-v2 nginx python3 python3-venv git
   sudo python3 -m venv /opt/awscli
   sudo /opt/awscli/bin/pip install --upgrade pip
   sudo /opt/awscli/bin/pip install awscli
   sudo ln -sf /opt/awscli/bin/aws /usr/local/bin/aws
   sudo systemctl enable --now docker nginx
   ```

2. Create the canonical service directories:

   ```bash
   sudo mkdir -p /srv
   sudo chown "$USER":"$USER" /srv
   cd /srv
   git clone <data_hub_repo_url> data_hub
   git clone <enrollment_portal_repo_url> enrollment_portal
   git clone <telemetry_website_repo_url> telemetry_website
   ```

3. Create the environment files:

   ```bash
   cp /srv/data_hub/.env.example /srv/data_hub/.env
   cp /srv/enrollment_portal/.env.example /srv/enrollment_portal/.env
   ```

4. Fill `/srv/data_hub/.env` at least with:

   - `DATA_HUB_PUBLIC_API_URL=https://example.com`
   - `DATA_HUB_MQTT_HOST=mqtt.example.com`
   - `DATA_HUB_ADMIN_TOKEN`
   - `DATA_HUB_SITE_CREDENTIAL_SECRET`
   - `DATA_HUB_MQTT_PASSWORD`
   - `DATA_HUB_EMQX_API_PASSWORD`
   - `DATA_HUB_EMQX_NODE_COOKIE`
   - `DATA_HUB_INFLUX_TOKEN`
   - `DATA_HUB_INFLUX_ADMIN_PASSWORD`

5. Fill `/srv/enrollment_portal/.env` at least with:

   - `ENROLLMENT_PORTAL_PUBLIC_BASE_URL=https://example.com`
   - `ENROLLMENT_PORTAL_HUB_ADMIN_API_URL=http://127.0.0.1:8000/api/v1/admin/invites`
   - `ENROLLMENT_PORTAL_HUB_ADMIN_TOKEN`
   - `AWS_REGION`
   - `ENROLLMENT_PORTAL_SES_FROM_EMAIL`
   - `ENROLLMENT_PORTAL_SES_CONFIGURATION_SET`
   - `ENROLLMENT_PORTAL_TURNSTILE_SITE_KEY`
   - `ENROLLMENT_PORTAL_TURNSTILE_SECRET_KEY`
   - `ENROLLMENT_PORTAL_SITE_METADATA_FIELDS`

Keep `DATA_HUB_SITE_CREDENTIAL_SECRET` stable once sites are enrolled.

## Public TLS On EC2

Use the same host-level Nginx + Certbot Route 53 model as the local self-hosted
stack.

The CDK-provisioned host installs Certbot in a dedicated virtual environment.
For a manually provisioned or older host, create or update that environment:

```bash
sudo mkdir -p /opt/certbot-route53
sudo chown "$USER":"$USER" /opt/certbot-route53
python3 -m venv /opt/certbot-route53
/opt/certbot-route53/bin/pip install --upgrade pip
/opt/certbot-route53/bin/pip install certbot certbot-dns-route53
```

Issue the apex-domain certificate:

```bash
sudo /opt/certbot-route53/bin/certbot certonly --dns-route53 -d example.com
```

Issue the MQTT certificate:

```bash
sudo /opt/certbot-route53/bin/certbot certonly --dns-route53 -d mqtt.example.com
```

Install the repo Nginx templates:

- [`config/nginx/hub.public-http.conf.example`](/ssd2/Gaian/Workspace/data_hub/config/nginx/hub.public-http.conf.example)
- [`config/nginx/hub.public.conf.example`](/ssd2/Gaian/Workspace/data_hub/config/nginx/hub.public.conf.example)

Point them at:

- `/etc/letsencrypt/live/example.com/fullchain.pem`
- `/etc/letsencrypt/live/example.com/privkey.pem`

The supported public Nginx shape is:

- serve `/` and `/quicksetup` from `/srv/telemetry_website/src`
- proxy `/enroll`, `/enroll/verify`, and `/enroll/static/*` to
  `127.0.0.1:8100`
- proxy `/api/v1/enrollment` and `/health` to `127.0.0.1:8000`
- return `404` for public access to admin APIs

Then validate and reload Nginx:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

Install the broker certificate into the repo-mounted EMQX path:

```bash
sudo /srv/data_hub/scripts/reload_public_tls.sh /etc/letsencrypt/live/mqtt.example.com
```

Create a Certbot deploy hook for automatic MQTT certificate rotation:

```bash
sudo tee /etc/letsencrypt/renewal-hooks/deploy/data_hub_public_tls.sh >/dev/null <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
/srv/data_hub/scripts/reload_public_tls.sh /etc/letsencrypt/live/mqtt.example.com
EOF
sudo chmod 0755 /etc/letsencrypt/renewal-hooks/deploy/data_hub_public_tls.sh
sudo /opt/certbot-route53/bin/certbot renew --dry-run
```

Install a persistent systemd service and timer. The timer runs twice daily,
adds a randomized delay to avoid synchronized renewal traffic, and catches up
after downtime:

```bash
sudo tee /etc/systemd/system/certbot-renew.service >/dev/null <<'EOF'
[Unit]
Description=Renew Let's Encrypt certificates with Certbot
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/opt/certbot-route53/bin/certbot renew --quiet --no-random-sleep-on-renew
EOF

sudo tee /etc/systemd/system/certbot-renew.timer >/dev/null <<'EOF'
[Unit]
Description=Run Certbot certificate renewal twice daily

[Timer]
OnCalendar=*-*-* 00,12:00:00
RandomizedDelaySec=3600
Persistent=true
Unit=certbot-renew.service

[Install]
WantedBy=timers.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now certbot-renew.timer
sudo systemctl start certbot-renew.service
sudo systemctl list-timers certbot-renew.timer --all
```

The one-off service start should exit successfully. After certificates become
eligible for renewal, the deploy hook reloads Nginx and rotates the certificate
copied into the EMQX bind mount.

## Start The Stack

Start the Hub stack:

```bash
cd /srv/data_hub
docker compose up -d --build
```

Start the portal:

```bash
cd /srv/enrollment_portal
docker compose up -d --build
```

Verify local health on the instance:

```bash
curl -sS http://127.0.0.1:8000/health
curl -sS http://127.0.0.1:8100/health
```

## Updating The Running Host

Use the scripts in [`/ssd2/Gaian/Workspace/infra`](/ssd2/Gaian/Workspace/infra)
for post-bootstrap updates.

Code change:

```bash
bash /ssd2/Gaian/Workspace/infra/scripts/deploy_ec2_service.sh data_hub
bash /ssd2/Gaian/Workspace/infra/scripts/deploy_ec2_service.sh enrollment_portal
bash /ssd2/Gaian/Workspace/infra/scripts/deploy_ec2_service.sh telemetry_website
```

Env-only change:

```bash
bash /ssd2/Gaian/Workspace/infra/scripts/sync_ec2_env.sh data_hub
bash /ssd2/Gaian/Workspace/infra/scripts/sync_ec2_env.sh enrollment_portal
```

If the production env files are not the same as your local workspace `.env`
files, use the script `--env-file` option and keep separate operator-managed
production env files.

The authoritative usage guide for those scripts is
[`/ssd2/Gaian/Workspace/infra/README.md`](/ssd2/Gaian/Workspace/infra/README.md).

Verify public surfaces externally:

```bash
curl -fsS https://example.com/health
curl -fsS https://example.com/quicksetup
openssl s_client -connect mqtt.example.com:8883 -servername mqtt.example.com </dev/null
```

Then complete one real Home Assistant managed enrollment using:

- Hub API URL: `https://example.com`
- enrollment token issued from `https://example.com/enroll`

## Persistence And Backups

Keep the current Docker named-volume model unchanged.
The persistence boundary is the dedicated encrypted EBS data volume backing the
Docker data root.

That means the persistent runtime data includes:

- `data-hub-data`
- `emqx-data`
- `influxdb-data`

Expectations:

- keep Docker's data root on the dedicated encrypted EBS volume
- use snapshots as the first backup boundary
- configure daily snapshots with AWS Backup or Data Lifecycle Manager
- rehearse restoring the instance and data volume before treating the
  deployment as production

For this first AWS target, do not redesign the storage layer.
Keep InfluxDB on the EC2 host and use EBS snapshots as the backup boundary.

## Validation Checklist

Confirm all of the following:

- `https://example.com/health` succeeds with a valid certificate
- `https://example.com/quicksetup` serves the website
- `https://example.com/enroll` serves the portal
- `mqtt.example.com:8883` succeeds with TLS hostname verification
- Home Assistant managed enrollment succeeds
- telemetry persists in InfluxDB
- `8000`, `8100`, `18083`, and `8086` are not publicly reachable
- no public SSH access exists
- operator access works through SSM
- certificate renewal and the MQTT deploy hook work
- snapshot and restore steps are documented and rehearsed

## Relationship To Local Self-Hosting

The local self-hosted runbooks remain supported as the secondary deployment
target for lab use and non-production self-hosting.

The AWS EC2 target is the primary production path because it keeps the same
application shape while giving you stronger host isolation, SSM-only operator
access, encrypted EBS persistence, and clean reproducible infrastructure through
CDK.
