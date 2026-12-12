# Security and operating boundaries

Use only for company-authorized adult staff exercises. The product implements controlled simulations, original educational content and authenticated learning. It does not collect target passwords, OTPs, payment details or device telemetry, and does not clone third-party login pages.

## Access and data handling

- Every company view validates an active membership and role. Employee records, reports, assignments, downloads and exports are scoped to that company. DPO support is explicit and read-only; normal company routes do not grant blanket platform-owner access.
- Passwords use Django hashing/validation. Login, MFA and recovery endpoints use shared database throttles. Production enforces TOTP for privileged accounts; recovery codes are hashed and single-use. MFA secrets are encrypted with an external Fernet key. Session timeout is configurable using `SESSION_COOKIE_AGE` (default 3,600 seconds).
- Company logos accept bounded raster images, are re-encoded as PNG and require authorized access. Suspicious evidence is plain text; it is neither fetched nor rendered as active email HTML. No evidence attachments are accepted in this release.
- Templates allow only p, br, strong, em, ul, ol, li, h2, h3, blockquote and a. Simulation email href values must be generated simulation/report placeholders. Active markup and external tracking images are rejected. Previews are sandboxed. Substitutions are escaped; they are not executable Django templates.
- CSRF protects state changes. Purpose-bound simulation links do not authenticate a user. Token pages use a strict-origin referrer policy to avoid exposing token paths while preserving same-origin local HTTP form verification. Authenticated and token responses use no-store.
- No public certificate verification endpoint is enabled. Certificates are private downloads available to the employee and authorized company roles.

## Email and subscription rules

Development defaults to loopback Mailpit and fails closed if external transport is selected. Live SMTP requires staging/production, explicit enablement and TLS. Verified recipient domains and active memberships are rechecked at sending. SMTP acceptance is not delivery proof. Unknown outcomes never automatically retry; platform operators reconcile them with the provider, record a reason and then decide whether a confirmed failed send can be retried.

Campaign quotas are reservations at scheduling. Expired trials and past-due accounts cannot launch campaigns or invite staff; assigned learning remains available only within grace. Suspended/cancelled organizations block tenant work except administrator billing access. Renewal and resumption are explicit. A message already in flight may complete while a campaign is paused or cancelled.

## Retention and recovery

Worker maintenance deletes raw Event rows older than company `retention_days` (default 90, configurable 7–730). It clears campaign token hashes and outbox bodies when the campaign expires; unique participant timestamps retain aggregate evidence. This deployment stores no raw IP/user-agent evidence in Event records. Persistent authentication throttle keys are one-way hashes and expire.

Former-employee profile anonymization is an explicit operator operation after the inactivity retention period:

```text
python manage.py anonymize_inactive company-slug
python manage.py anonymize_inactive company-slug --apply --reason "Verified client retention request"
```

The first command previews. Applying removes the membership's profile/custom fields, replaces tenant participant identifiers, expires invitations/tokens, removes related message bodies and former employee ticket text, and preserves aggregated learning/campaign records. It does not alter an identity still used by another company. An anonymized membership cannot be reactivated; invite a new identity when appropriate. Schedule this command under the client's documented retention policy if automatic inactive-profile processing is desired.

This is **not a complete legal erasure engine**: audit entries, billing records, authored educational content, other people's report text and backups may still contain information. Those records need a separately approved retention/review process. Audit events are append-only through application routes, not tamper-proof against database administrators. Configure backup retention separately; preserve financial records according to client policy.

For a privileged account that has lost its authenticator and recovery codes, independently verify the account owner, then use the server operator command:

```text
python manage.py recover_mfa owner@company.example --reason "Identity independently verified under ticket 123"
```

It requires interactive email confirmation, records the reason, invalidates sessions and makes the current password unknown. The verified owner uses password recovery and re-enrolls MFA. Do not use this command as a routine login shortcut.

## Before real use

Replace all placeholder configuration, use a fresh production DB, require HTTPS/MFA, keep MySQL/Gunicorn private and verify DNS/SMTP configuration. Review the production checklist and perform your own security acceptance and backup restore drill. No security certification, legal compliance guarantee, phishing detection accuracy, or unlimited delivery throughput is implied by this implementation.
