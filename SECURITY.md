# Security

Report a problem privately to the maintainers of your copy of this project. Do not include patient data. Do not open a public issue for a security flaw.

The project is a research prototype. No outside party has tested its security.

## Controls

| Area | Control |
|---|---|
| Passwords | Argon2id, at least 12 characters, very simple ones refused (not a full breached-password check), lockout after 6 failures |
| Sessions | 20-minute access token held in memory. Refresh token in an HttpOnly, SameSite=Strict cookie, replaced on each use. Reuse ends the session |
| Two-step sign-in | Authenticator codes. Optional for each user |
| Access | Permission check on every route. A record from another hospital looks like a missing one |
| Administrators | Cannot open cases |
| Uploads | Type is read from content. Limits on size, files and archive expansion. Unsafe paths refused. Images are re-encoded |
| Storage | AES-256-GCM, with each file bound to its own path |
| Models | SHA-256 checked before loading. Weights-only loading |
| Knowledge base | New documents wait for approval. Instruction-like text blocks approval |
| Audit | Each entry includes the hash of the previous one |
| Browser | Content security policy, no framing, no referrer |

## Threat model

| Threat | Example | Defence | Gap |
|---|---|---|---|
| Stolen account | Reused password | Lockout, two-step sign-in, short tokens | Two-step sign-in is not forced |
| Cross-hospital access | Guessing an id | Hospital check returns 404. Tested | |
| Malicious file | ZIP bomb, fake extension | Content checks and limits. Tested | Parsers run in the API process, not a sandbox |
| Stolen disk | Laptop theft | Encrypted files and clinical fields | Case codes, ages, dates and lesion measurements are not field-encrypted. Use full-disk encryption |
| Lost key | Server failure | Documented backup duty | No key rotation or key vault |
| Insider | Curious staff | Audit of every view, limited roles | No automatic alerts |
| Log tampering | Deleted entry | Hash chain. Tested | An attacker who controls the database could rewrite the whole chain. Copy the latest hash elsewhere |
| Prompt injection | Text in a guideline or scan | Text is data, tools are fixed, quarantine. Tested | Pattern matching can miss new wording |
| Data leak to AI services | Case text sent out | Off by default, blocked by policy, no code path sends case data | |
| Flooding | Many requests | Limits per address | Kept in one process's memory |

## Before production
Force HTTPS and two-step sign-in, use a managed key store, set up backups and restore tests, isolate the file parsers, send the audit log elsewhere, and commission a penetration test.

## Known dependency issue
`pip-audit` reports CVE-2026-137940 in Pillow 13.0.0 (checked 23 December 2026, no fixed version listed). It needs a crafted TIFF and the ImageMath feature. This app never uses ImageMath and opens only PNG and JPEG through Pillow. CI skips this one entry. Remove the exception once a fix is out.
