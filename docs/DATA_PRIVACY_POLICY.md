# Data Privacy Policy (internal engineering draft)

Status: **draft for design purposes.** It is not legal advice and not a public privacy notice. A qualified lawyer must review it before real data is processed.

## Rules during development

1. Synthetic data only. No real company, customer or employee records.
2. Never place real data or documents in the project folder. The repository will be public, and cloud coding assistants can read files in the workspace.
3. No business data goes to external AI providers.

## What we plan to store

| Category | Examples | Why | Minimization |
|---|---|---|---|
| Account | Email, password hash, role, MFA secret | Login | No phone or address |
| Sales and inventory | Products, quantities, prices, dates | Core features | Only mapped columns |
| Customers | Customer code | Repeat-purchase analysis | **No names, phones, emails or addresses** |
| Suppliers | Business name, lead time | Reordering | No personal contacts in MVP |
| Documents | Contracts, policies (from Phase 7) | Question answering | Users are told what not to upload |
| AI activity | Conversations, tool calls, timings | Features and reliability | Metrics stored without prompt text |
| Security records | Audit and access logs, IP address | Security | Restricted access |

Employee records are not collected beyond user accounts.

**Note:** an uploaded file can contain personal data in columns we do not import. That is why original files are deleted quickly.

## Retention (proposed, needs approval)

| Data | Kept for |
|---|---|
| Original uploaded data files | 7 days after successful import |
| Failed uploads and error rows | 7 days |
| Sales, inventory, documents | Until the organization deletes them |
| Conversations and agent checkpoints | 90 days |
| Sessions and refresh tokens | 30 days after expiry |
| Application and security logs | 180 days (CERT-In expects a rolling 180 days) |
| Audit log | 1 year |
| Backups | 30 days |

Retention is enforced by a scheduled job and tested.

## Deletion

- **Dataset or document:** rows, chunks, embeddings and files are removed, and derived forecasts and reports are removed or marked stale.
- **Organization:** owner re-authenticates, 7-day cancellable grace period, then all tenant rows, files and checkpoints are purged.
- **Backups** are not edited. Deleted data disappears as they expire. After a restore, later deletions are applied again from a deletion record.
- Physical erasure on modern SSDs and cloud storage cannot be guaranteed by the application. Encryption at rest covers that gap.

## People's rights

The design must support access, correction, export and deletion requests. Where a business uploads data about its own customers, that business is normally responsible for the lawful basis and NEXUS AI processes on its behalf. A lawyer must confirm the roles.

## Sharing

No sale of data, no advertising use, no training of models on customer data. Any future processor (for example a cloud host) is listed here before use.

## Legal points to verify before launch

- **India, Digital Personal Data Protection Act 2023 and Rules 2025.** Rules were notified in November 2025. Main duties are reported to apply from about May 2027, and the timetable may change. Check the official gazette.
- **CERT-In directions (2022):** 6-hour incident reporting and 180-day log retention, with requirements about where logs are kept.
- Whether customers require data to stay in India (affects cloud region).
- Laws of any other country where users are located.

Sources consulted on 2026-12-13 (secondary, not the official texts): [EY on DPDP](https://www.ey.com/en_in/insights/cybersecurity/transforming-data-privacy-digital-personal-data-protection-rules-2025), [Linklaters on CERT-In](https://www.linklaters.com/en/insights/blogs/digilinks/2022/may/india-new-and-onerous-cyber-security-framework-and-breach-reporting-obligations).
