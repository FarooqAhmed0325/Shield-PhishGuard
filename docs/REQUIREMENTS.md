# Implementation map

| Area | Main implementation | Verification |
| --- | --- | --- |
| HTML/CSS + Django + MySQL | `config/`, `guard/templates/`, `guard/static/` | Fresh MySQL 8.4 install, migration checks, desktop/mobile browser flow |
| Multi-company SaaS | `models.Membership`, `access.py`, scoped view modules | Foreign company list/detail/edit/export/certificate/invoice denial tests |
| Authentication | `auth_views.py`, `auth.py`, recovery commands | CSRF, persistent login throttles, MFA replay and one-use recovery tests |
| Staff onboarding | `org_views.py`, `services.invite_member`, CSV preview | Invitation acceptance, no password overwrite, seat cap/transaction rollback, foreign department denial |
| Company customization | `forms.py`, `org_views.py`, Organization/CustomField | Typed validation, employee editing, scoped forms; UI screen smoke |
| Domain authorization | DNS challenge in `org_views.domain_page` | Development bypass constrained to fictional demo/Mailpit; public DNS check requires staging |
| Safe email content | Content versions, sanitizer, placeholder renderer | Malicious markup and unsupported URL tests, browser preview screens |
| Campaign state machine | `services.campaign_action`, `campaign_views.py` | Approval permissions, digest invalidation, quotas/seat checks, UI approval flow |
| Scheduling and delivery | `worker.py`, Job/Outbox | MySQL concurrent job claims, retry/lease/unknown states; real local Mailpit SMTP |
| Simulation metrics | `campaign_views.simulation`, Event/Participant | GET vs POST, CSRF, deduplication, cancellation and wrong-purpose tokens |
| Training and certificates | `learning_views.py`, grading services, `pdf.py` | Server-side answers, frozen content, idempotency, permissions; browser pass/download |
| Suspicious-message reviews | Report/ReportComment and learning views | Employee submission, manager resolution, foreign ticket denial |
| Reports | `report_views.py`, `services.report_rows`, `pdf.py` | Unknown-denominator exclusion, N/A, CSV escaping/zero, saved columns, browser CSV/PDF |
| Subscription/manual billing | Subscription, Invoice/Payment, platform views | Expiry/grace, suspended sending, invoice idempotency and payment reversals |
| Privacy and recovery | `middleware.py`, worker maintenance, operator commands | Log redaction, tenant-preserving anonymization, safe email backend |
| Windows local startup | `setup_local.ps1`, `start_local.ps1`, `scripts/configure.py` | CPython 3.12 Windows wheel availability; full Windows execution remains to be confirmed on Windows |
| VPS deployment | `deploy/`, `docs/DEPLOYMENT.md` | Production Django checks; real Hostinger/Nginx/systemd/TLS/SMTP acceptance remains required |
| Backup and restore | `scripts/backup.py` and deployment guide | Real MySQL dump/restore with matching representative table counts; private-upload bytes round-trip |

## Deliberate release boundaries

The following are outside the requested first release: live payment gateways, bank reconciliation APIs, SSO, inbox antivirus/detection, browser extensions, website cloning and mobile applications. Evidence attachments and public certificate verification are omitted; authenticated text tickets and private PDF certificates work. English UI and seed material are provided; authors can mark RTL lesson bodies, but no complete Urdu interface is claimed.

A campaign uses one wizard-style configuration form followed by a review/approval detail screen. Participants are selected individually from active members; the frozen review list includes departments. Reports are bounded to 500 matching campaigns, with scope disclosed. Large-scale load testing, independent penetration testing and Windows/Hostinger execution were not performed in the build environment. Operational acceptance is documented, not implied by source delivery.
