# Data processing agreement (template)

> Template for business customers (for example a small office monitoring its
> staff's PCs). Fill in the [BRACKETS] and have it reviewed by a lawyer
> before use; see [legal-checklist.md](legal-checklist.md).

**Between** [CUSTOMER NAME, ADDRESS] ("Controller") **and** [LECTIO OPERATOR NAME,
ADDRESS] ("Processor"). Effective [DATE].

## 1. Subject and duration
The Processor runs Lectio for the Controller for as long as the Controller has a
Lectio account. On deletion of the account all personal data is erased at once
(backups, if any, within [30] days).

## 2. Data processed

| Category | Data | Kept |
| --- | --- | --- |
| Account | name, email, password hash, sign-in times, Google id | while the account exists |
| Activity | sign-ins with browser and partly hidden IP address, alerts, fixes | 7 days |
| PC readings | temperatures, load, memory, drives, network rates, busiest program names | 7 days raw; summaries 90 days / 2 years |
| Security | antivirus state, threat names and file paths | latest + 30 days of threats |
| Location (opt-in) | position or city estimate | 30 days |
| Reports, outages, AI scripts | daily reports, unexpected-shutdown records, scripts written by Lectio AI | 30 days |

Data subjects: the Controller's users and the people who use the monitored PCs.

## 3. Processor duties
- Process only on the Controller's instructions (using Lectio as documented).
- Keep staff bound to confidentiality.
- Security measures: [security-assessment.md](security-assessment.md) (encryption in transit, hashed passwords and device keys, per-account isolation, rate limits, retention limits).
- Help the Controller answer data-subject requests (access, deletion: account deletion erases everything).
- Report a personal-data breach without undue delay, within [48] hours ([incident-response.md](incident-response.md)).

## 4. Sub-processors

| Sub-processor | Purpose | Location |
| --- | --- | --- |
| Render | API hosting | [REGION] |
| Vercel | website hosting | global edge |
| MongoDB Atlas | database | [REGION] |
| SendLiberty (Gmail sender) | email | [REGION] |
| GitHub | encrypted database backups, 30 days | United States |
| Google (Gemini API) | AI explanations and scripts (alert facts only, no names or emails) | [REGION] |

The Processor tells the Controller [30] days before adding or replacing a sub-processor.

## 5. Transfers, audits, end
- Transfers outside [JURISDICTION] rely on [STANDARD CONTRACTUAL CLAUSES / ADEQUACY].
- The Controller may audit once a year with [30] days' notice.
- Governing law: [LAW].

Signed: ______________________ (Controller) ______________________ (Processor)
