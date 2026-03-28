# Self-Service Enrollment Portal

This document defines the recommended next step after manual admin-issued
`enrollment_token` distribution.

The goal is to reduce operator friction without turning `data_hub` into an
account platform.

## Default Recommendation

Build a small self-service enrollment portal.
Do not build full user accounts.

The portal should:

1. collect a small access request
2. verify the user's email address
3. attach optional site metadata once at invite issuance
4. issue a single-use short-lived `enrollment_token`
5. show the token to the user

The portal should not expose the Hub admin bearer token to the browser.

## Why Not Full Accounts

Traditional accounts add a lot of complexity that is not core to the telemetry
product:

- passwords
- resets
- sessions
- account recovery
- more stored personal data
- more abuse and privacy handling

That raises risk and friction without materially improving the Home Assistant
setup flow.

## Recommended Architecture

Keep `data_hub` unchanged as the system of record for invite issuance and site
enrollment.

Add one small public portal service that sits in front of the private admin
invite API.

Recommended shape on the same host:

- `https://hub.<domain>/request-access` for the portal UI
- `https://hub.<domain>/verify` for verification and token display
- `https://hub.<domain>/api/v1/enrollment` remains the Home Assistant
  enrollment API

Keep the `data_hub` admin invite API private and local-only:

- portal backend -> `http://127.0.0.1:8000/api/v1/admin/invites`
- browser never talks to the admin invite API directly

This keeps the external system simple:

- one public Hub domain
- one public MQTT broker domain
- no public admin API
- no user passwords

## Recommended User Flow

1. User opens the portal.
2. User enters:
   - email
   - optional name
3. Portal completes human verification with Turnstile.
4. Portal sends a verification code through Amazon SES.
5. User enters the verification code in the portal.
6. Portal backend issues an invite through the private admin API with:
   - optional `site_metadata`
   - `max_uses=1`
   - short expiry
   - a traceable operator note
7. Portal shows the `enrollment_token`.
8. User pastes the token into `ha_telemetry`.

## Portal Defaults

Use these defaults for first rollout:

- one token per verified request
- `max_uses=1`
- `expires_in_hours=1`
- token shown once in the browser after verification
- remote commands remain unsupported

Suggested invite note format:

`portal:<request_id>:<email>`

That keeps operator audit trails usable without duplicating the raw email
address elsewhere.

## Security Controls

Minimum controls for a public portal:

- email verification before token issuance
- rate limiting per IP and per email
- Cloudflare Turnstile on request submission with server-side verification
- short token expiry
- single-use tokens
- structured audit logging
- abuse monitoring

The portal should store only the minimum data needed to operate.

## Minimal Portal Data Model

Suggested request record:

- `request_id`
- `email`
- `name`
- `site_metadata`
- `status`
- `requested_at`
- `issued_at`
- `invite_id`

Suggested statuses:

- `pending_verification`
- `token_issued`

## Operator Policy Options

Two viable rollout modes:

- automatic issuance after email verification
- approval queue after email verification

Recommended default:

- small early rollout: approval queue
- later broader rollout: automatic issuance with rate limits and abuse controls

The scaffolded service in this workspace implements automatic issuance after
email verification code entry and Turnstile verification.

## What Not To Do

Avoid these shapes:

- anonymous public token issuance with no verification
- exposing the `data_hub` admin bearer token to frontend code
- bolting password-based account management into `data_hub`
- making the browser call `/api/v1/admin/invites` directly

## Implementation Boundary

This portal should be a separate service from `data_hub`.

Reason:

- `data_hub` stays focused on enrollment, broker coordination, and telemetry
- portal logic stays isolated from core Hub runtime
- security boundaries remain clearer
- site metadata can be collected once during portal verification instead of being
  repeated in MQTT payloads

The supported portal implementation can also attach a country-specific optional
electricity site reference and store it generically as:

- `site_reference_scheme`
- `site_reference_value`

For the first implementation, a small FastAPI service on the same EC2 host is
enough. The supported production delivery path is Amazon SES using the EC2
instance role, not a third-party SMTP relay.

The scaffolded implementation lives at:

- [`/ssd2/Gaian/Workspace/enrollment_portal`](/ssd2/Gaian/Workspace/enrollment_portal)

For the exact validated Turnstile widget setup, portal environment values, and
browser flow, use:

- [`/ssd2/Gaian/Workspace/enrollment_portal/README.md`](/ssd2/Gaian/Workspace/enrollment_portal/README.md)

## Rollout Sequence

1. Keep the current manual invite flow working.
2. Build the portal as a separate service.
3. Add email verification and token issuance through the private admin API.
4. Test with a private beta.
5. Decide later whether operator approval remains required.
