# Standards map for the checklist

This file maps the S items (S1 to S30) and the C items (C1 to C22) of [the checklist](checklist.md) to requirements in
published standards. The A items come from the customer's request and are not mapped.

**Rule used.** Every identifier below was read in a text fetched on 2026-12-31. None was written from memory. Where no
text could be read, or no requirement really fits, the row says so.

## Standards, versions and how each was read

Date of access for all sources: 2026-12-31.

| Standard | Version, as the source states it | How it was read | Confidence |
|---|---|---|---|
| OWASP Application Security Verification Standard (ASVS) | "Version 5.0.0, May 2025" (frontispiece) | Full text, from the project's repository `github.com/OWASP/ASVS`, branch `v5.0.0`, folder `5.0/en`, commit `c0930bf` | High. Identifiers and levels are copied from the requirement tables |
| OWASP Top 10 | "OWASP Top 10:2025 (Final)" (repository README); the introduction calls it the 8th installment | Full text, from `github.com/OWASP/Top10`, folder `2025/docs/en`, commit `3a31f35` | High |
| The Twelve-Factor App | No version number. Repository state of 2026-11-19 | Full text, from `github.com/heroku/12factor`, folder `content/en`, commit `5d2c4da`. This is the source of 12factor.net | High |
| ISO/IEC 25010 | 2023 edition (Edition 2, November 2023), nine characteristics | **Not the standard itself.** Names and definitions come from a secondary source: the arc42 quality model, `github.com/arc42/quality.arc42.org-site`, commit `7990752`, which quotes ISO/IEC 25010:2023 | Medium. See the two notes below |
| GDPR, Regulation (EU) 2016/679 | As enacted in 2016 | **Article text was not read.** Article numbers and titles were confirmed only through web search result summaries that point at gdpr-info.eu, eur-lex.europa.eu and legislation.gov.uk | Low to medium. Check before the freeze |

**What could not be fetched.** owasp.org, 12factor.net, iso25000.com, gdpr-info.eu and eur-lex.europa.eu were blocked
by the session's network settings. The three GitHub repositories above hold the same text as the OWASP and
Twelve-Factor sites. iso25000.com was not read at all. The GDPR URLs in the tables are where the search results
pointed; the pages themselves were not opened.

**ISO note 1.** The secondary source lists *Testability* under *Flexibility*. A web search summary of another
secondary source places it under *Maintainability*. This could not be settled without the paywalled text. The tables
write "Testability" without a parent.

**ISO note 2.** ISO/IEC 25010 has no numbered requirements. It names characteristics. A row that cites it shows which
quality an item belongs to. It does not show that the standard demands the item.

## How to read the tables

- **(L1), (L2), (L3)** is the ASVS level of the requirement, copied from the standard.
- **Partial** means the requirement covers only part of the item, or is only close to it.
- **[secondary source]** and **[search summary only]** mark the two weaker kinds of evidence described above.
- The source URL is the file the text was read in. For ASVS and Top 10 the same text is published on owasp.org.

## A finding that matters for the checklist's own claim

The checklist says the S items follow ASVS "at its first level". In ASVS 5.0.0 this holds for only part of them.
For these items the only requirement that fits is **level 2 or 3**: S6 (password hashing, 11.4.2), S11 (mass
assignment, 15.3.3), S16 (mail injection and anti-automation, 1.3.11 and 2.4.1), S18 (double booking, 2.3.4), S20
(transactions, 2.3.3), S25 (sensitive data in logs, 16.2.5), S29 (secrets in code, 13.3.1), and C4 (error messages,
16.5.1). The second half of S9 (not revealing whether an address has an account) is level 3 (6.3.8). S23, S24, S27
and S28 have no ASVS requirement; they rest on the Twelve-Factor App or the GDPR. The sentence in the checklist should
be changed, or these items should name their real source.

## 2. Accounts and access (S)

| Item | Standard | Requirement | What it says | Source URL |
|---|---|---|---|---|
| S1 | ASVS 5.0.0 | 8.2.2 (L1) | Access to specific data items is limited to consumers with explicit permission (IDOR, BOLA). | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x17-V8-Authorization.md |
| S1 | Top 10:2025 | A01:2025 Broken Access Control | Lists viewing or editing someone else's account by giving its identifier. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A01_2025-Broken_Access_Control.md |
| S2 | ASVS 5.0.0 | 8.2.2 (L1) | Same requirement: data-specific access needs explicit permission. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x17-V8-Authorization.md |
| S2 | ASVS 5.0.0 | 8.4.1 (L2) | Multi-tenant applications use cross-tenant controls. Fits if a clinic counts as a tenant. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x17-V8-Authorization.md |
| S3 | ASVS 5.0.0 | 15.3.1 (L1) | Return only the required subset of fields from a data object. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x24-V15-Secure-Coding-and-Architecture.md |
| S3 | ASVS 5.0.0 | 8.2.3 (L2) | Field-level access is limited to consumers with explicit permission (BOPLA). | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x17-V8-Authorization.md |
| S4 | ASVS 5.0.0 | 8.2.1 (L1) | Function-level access is restricted to consumers with explicit permissions. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x17-V8-Authorization.md |
| S4 | ASVS 5.0.0 | 8.3.1 (L1) | Authorization rules are enforced at a trusted service layer, not in the client. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x17-V8-Authorization.md |
| S5 | ASVS 5.0.0 | 8.2.1 (L1) | Partial. Same function-level rule. ASVS 5.0.0 has no separate "every endpoint needs login" requirement. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x17-V8-Authorization.md |
| S5 | Top 10:2025 | A01:2025 Broken Access Control | Lists force browsing to authenticated pages as an unauthenticated user. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A01_2025-Broken_Access_Control.md |
| S6 | ASVS 5.0.0 | 11.4.2 (L2) | Passwords are stored with an approved, computationally intensive key derivation function. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x20-V11-Cryptography.md |
| S6 | Top 10:2025 | A07:2025 Authentication Failures | Lists plain text, encrypted or weakly hashed password stores. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A07_2025-Authentication_Failures.md |
| S7 | ASVS 5.0.0 | 6.3.1 (L1) | Controls against credential stuffing and password brute force are implemented as documented. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x15-V6-Authentication.md |
| S7 | ASVS 5.0.0 | 6.1.1 (L1) | Documentation defines rate limiting and anti-automation, and how malicious lockout is prevented. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x15-V6-Authentication.md |
| S7 | Top 10:2025 | A07:2025 Authentication Failures | Lists brute force attacks that are not quickly blocked. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A07_2025-Authentication_Failures.md |
| S8 | ASVS 5.0.0 | 7.4.1 (L1) | After logout or expiration the application disallows any further use of the session. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x16-V7-Session-Management.md |
| S8 | ASVS 5.0.0 | 7.3.1 (L2) | There is an inactivity timeout. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x16-V7-Session-Management.md |
| S8 | ASVS 5.0.0 | 7.3.2 (L2) | There is an absolute maximum session lifetime. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x16-V7-Session-Management.md |
| S9 | ASVS 5.0.0 | 6.4.1 (L1) | Partial. System generated initial passwords or activation codes are random, short-lived or single use. Reset links are not named. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x15-V6-Authentication.md |
| S9 | ASVS 5.0.0 | 6.4.3 (L2) | A secure process for resetting a forgotten password exists and does not bypass MFA. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x15-V6-Authentication.md |
| S9 | ASVS 5.0.0 | 6.3.8 (L3) | Valid users cannot be deduced from failed challenges; also for registration and forgot password. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x15-V6-Authentication.md |
| S9 | Top 10:2025 | A07:2025 Authentication Failures | Lists weak or ineffective credential recovery and forgot-password processes. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A07_2025-Authentication_Failures.md |
| S10 | ASVS 5.0.0 | 6.3.2 (L1) | Default user accounts such as root, admin or sa are absent or disabled. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x15-V6-Authentication.md |
| S10 | ASVS 5.0.0 | 13.2.3 (L2) | Service credentials are not default credentials. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x22-V13-Configuration.md |
| S10 | Top 10:2025 | A02:2025 Security Misconfiguration | Lists default accounts whose passwords are still enabled and unchanged. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A02_2025-Security_Misconfiguration.md |
| S11 | ASVS 5.0.0 | 15.3.3 (L2) | Countermeasures against mass assignment: allowed fields are limited per controller and action. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x24-V15-Secure-Coding-and-Architecture.md |
| S11 | Top 10:2025 | A01:2025 Broken Access Control | Lists elevation of privilege beyond that expected of the logged in user. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A01_2025-Broken_Access_Control.md |

## 3. Hostile and wrong input (S)

| Item | Standard | Requirement | What it says | Source URL |
|---|---|---|---|---|
| S12 | ASVS 5.0.0 | 1.2.1 (L1) | Output encoding for HTTP responses and HTML fits the context. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x10-V1-Encoding-and-Sanitization.md |
| S12 | ASVS 5.0.0 | 3.2.2 (L1) | Content meant as text is shown with safe rendering functions. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x12-V3-Web-Frontend-Security.md |
| S12 | Top 10:2025 | A05:2025 Injection | Category includes Cross-site Scripting. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A05_2025-Injection.md |
| S13 | ASVS 5.0.0 | 1.2.4 (L1) | Database queries use parameterized queries, ORMs, or are otherwise protected from injection. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x10-V1-Encoding-and-Sanitization.md |
| S13 | Top 10:2025 | A05:2025 Injection | Lists dynamic queries without context-aware escaping. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A05_2025-Injection.md |
| S14 | ASVS 5.0.0 | 3.5.1 (L1) | Cross-origin requests to sensitive functions are checked, e.g. with anti-forgery tokens (CSRF). | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x12-V3-Web-Frontend-Security.md |
| S14 | ASVS 5.0.0 | 3.5.3 (L1) | Sensitive functions use POST, PUT, PATCH or DELETE, not safe methods. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x12-V3-Web-Frontend-Security.md |
| S14 | ASVS 5.0.0 | 3.3.2 (L2) | Each cookie's SameSite attribute is set according to the cookie's purpose. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x12-V3-Web-Frontend-Security.md |
| S15 | ASVS 5.0.0 | 2.2.1 (L1) | Input is validated against business or functional expectations. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x11-V2-Validation-and-Business-Logic.md |
| S15 | ASVS 5.0.0 | 2.2.2 (L1) | Input validation is enforced at a trusted service layer. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x11-V2-Validation-and-Business-Logic.md |
| S15 | ASVS 5.0.0 | 16.5.3 (L2) | The application fails gracefully and securely, also on exceptions. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x25-V16-Security-Logging-and-Error-Handling.md |
| S15 | Top 10:2025 | A10:2025 Mishandling of Exceptional Conditions | New category on improper error handling and abnormal conditions. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A10_2025-Mishandling_of_Exceptional_Conditions.md |
| S16 | ASVS 5.0.0 | 1.3.11 (L2) | User input is sanitized before it is passed to mail systems (SMTP or IMAP injection). | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x10-V1-Encoding-and-Sanitization.md |
| S16 | ASVS 5.0.0 | 2.4.1 (L2) | Anti-automation controls protect against excessive calls, e.g. garbage-data creation. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x11-V2-Validation-and-Business-Logic.md |
| S17 | ASVS 5.0.0 | 4.1.1 (L1) | Every response with a body has a Content-Type header that matches the content, with charset. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x13-V4-API-and-Web-Service.md |
| S17 | ASVS 5.0.0 | 3.3.1 (L1) | Cookies have the Secure attribute and a __Host- or __Secure- name prefix. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x12-V3-Web-Frontend-Security.md |
| S17 | ASVS 5.0.0 | 3.3.4 (L2) | Cookies not meant for scripts have the HttpOnly attribute. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x12-V3-Web-Frontend-Security.md |
| S17 | ASVS 5.0.0 | 3.3.2 (L2) | SameSite is set according to the cookie's purpose. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x12-V3-Web-Frontend-Security.md |
| S17 | ASVS 5.0.0 | 3.4.6 (L2) | CSP frame-ancestors is sent on every response, so the app cannot be embedded by default. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x12-V3-Web-Frontend-Security.md |
| S17 | ASVS 5.0.0 | 3.4.4 (L2) | All responses carry X-Content-Type-Options: nosniff. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x12-V3-Web-Frontend-Security.md |
| S17 | Top 10:2025 | A02:2025 Security Misconfiguration | Lists a server that does not send security headers. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A02_2025-Security_Misconfiguration.md |

## 4. The data stays right (S)

| Item | Standard | Requirement | What it says | Source URL |
|---|---|---|---|---|
| S18 | ASVS 5.0.0 | 2.3.4 (L2) | Business logic level locking so limited resources (seats, delivery slots) cannot be double-booked. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x11-V2-Validation-and-Business-Logic.md |
| S18 | ASVS 5.0.0 | 15.4.2 (L3) | A check on a resource's state and the action that depends on it are one atomic operation. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x24-V15-Secure-Coding-and-Architecture.md |
| S19 | — | no matching requirement found | ASVS 2.3.4 (L2) asks for locking at the business logic level. No requirement read asks for a database constraint. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x11-V2-Validation-and-Business-Logic.md |
| S20 | ASVS 5.0.0 | 2.3.3 (L2) | Transactions are used so a business operation succeeds entirely or is rolled back. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x11-V2-Validation-and-Business-Logic.md |
| S21 | — | no matching requirement found | ASVS 16.2.2 (L2) covers time zones in log timestamps only. Nothing read covers daylight saving time in stored data. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x25-V16-Security-Logging-and-Error-Handling.md |
| S22 | — | no matching requirement found | No requirement on referential integrity was found in the texts read. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x11-V2-Validation-and-Business-Logic.md |
| S23 | Twelve-Factor | XII. Admin processes | Database migrations are one-off admin processes. Admin code ships with the application code. Not an ASVS item. | https://github.com/heroku/12factor/blob/master/content/en/admin-processes.md |
| S24 | Twelve-Factor | VI. Processes | Processes are stateless. Data that must persist is stored in a stateful backing service. Not an ASVS item. | https://github.com/heroku/12factor/blob/master/content/en/processes.md |
| S24 | ISO/IEC 25010:2023 | Reliability: Recoverability | Recover the data affected by a failure and re-establish the desired state. [secondary source] | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/R/recoverability.md |

## 5. When something fails (C)

| Item | Standard | Requirement | What it says | Source URL |
|---|---|---|---|---|
| C1 | ISO/IEC 25010:2023 | Reliability: Fault tolerance | Operate as intended despite hardware or software faults. [secondary source] | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/F/fault-tolerance.md |
| C1 | ISO/IEC 25010:2023 | Reliability: Recoverability | Recover data and re-establish the desired state after an interruption or failure. [secondary source] | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/R/recoverability.md |
| C1 | ASVS 5.0.0 | 16.5.2 (L2) | The application continues to operate securely when external resource access fails. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x25-V16-Security-Logging-and-Error-Handling.md |
| C1 | Top 10:2025 | A10:2025 Mishandling of Exceptional Conditions | Category on failing to prevent, detect and respond to unusual situations. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A10_2025-Mishandling_of_Exceptional_Conditions.md |
| C2 | ISO/IEC 25010:2023 | Reliability: Fault tolerance | Operate as intended despite hardware or software faults. [secondary source] | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/F/fault-tolerance.md |
| C2 | Twelve-Factor | IX. Disposability | Partial. Workers return the current job to the queue; processes are robust against sudden death. | https://github.com/heroku/12factor/blob/master/content/en/disposability.md |
| C2 | ASVS 5.0.0 | 16.5.2 (L2) | Continue to operate securely when external resource access fails (graceful degradation). | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x25-V16-Security-Logging-and-Error-Handling.md |
| C3 | Twelve-Factor | IX. Disposability | Partial. The app is architected to handle unexpected, non-graceful terminations. "Send once" is not stated. | https://github.com/heroku/12factor/blob/master/content/en/disposability.md |
| C3 | Twelve-Factor | VI. Processes | Partial. Processes are stateless and share-nothing, so several copies can run. | https://github.com/heroku/12factor/blob/master/content/en/processes.md |
| C4 | ASVS 5.0.0 | 16.5.1 (L2) | A generic message is returned on errors; no stack traces, queries, secret keys or tokens. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x25-V16-Security-Logging-and-Error-Handling.md |
| C4 | Top 10:2025 | A02:2025 Security Misconfiguration | Lists error handling that reveals stack traces or overly informative messages. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A02_2025-Security_Misconfiguration.md |
| C5 | — | no matching requirement found | No health-check requirement in the texts read. ASVS 13.4.5 (L2) only says monitoring endpoints are not exposed unless intended. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x22-V13-Configuration.md |

## 6. Patients' data (S)

| Item | Standard | Requirement | What it says | Source URL |
|---|---|---|---|---|
| S25 | ASVS 5.0.0 | 16.2.5 (L2) | Logging of sensitive data follows its protection level; credentials may not be logged, tokens only hashed or masked. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x25-V16-Security-Logging-and-Error-Handling.md |
| S25 | Top 10:2025 | A09:2025 Security Logging & Alerting Failures | Lists logging sensitive information that should not be logged, such as PII or PHI. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A09_2025-Security_Logging_and_Alerting_Failures.md |
| S26 | ASVS 5.0.0 | 14.2.1 (L1) | Sensitive data goes in the HTTP body or headers; the URL and query string hold none. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x23-V14-Data-Protection.md |
| S27 | GDPR | Art. 17 | Right to erasure. [search summary only] | https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng |
| S27 | GDPR | Art. 5(1)(c) | Data minimisation: personal data is adequate, relevant and limited to what is necessary. [search summary only] | https://gdpr-info.eu/art-5-gdpr/ |
| S27 | ASVS 5.0.0 | 14.2.7 (L3) | Partial. Outdated or unnecessary sensitive data is deleted, by schedule or as the situation requires. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x23-V14-Data-Protection.md |
| S28 | GDPR | Art. 15 | Right of access by the data subject. [search summary only] | https://www.legislation.gov.uk/eur/2016/679/article/15 |
| S29 | ASVS 5.0.0 | 13.3.1 (L2) | A secrets management solution is used. Secrets must not be in source code or build artifacts. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x22-V13-Configuration.md |
| S29 | Twelve-Factor | III. Config | Config, including credentials, is kept strictly apart from code, in environment variables. | https://github.com/heroku/12factor/blob/master/content/en/config.md |
| S29 | Top 10:2025 | A04:2025 Cryptographic Failures | Asks whether crypto keys are checked into source code repositories. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A04_2025-Cryptographic_Failures.md |
| S30 | ASVS 5.0.0 | 12.2.1 (L1) | TLS is used for all client connections to external HTTP services, with no insecure fallback. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x21-V12-Secure-Communication.md |
| S30 | ASVS 5.0.0 | 3.3.1 (L1) | Cookies have the Secure attribute. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x12-V3-Web-Frontend-Security.md |
| S30 | ASVS 5.0.0 | 4.1.2 (L2) | Only user-facing endpoints redirect from HTTP to HTTPS. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x13-V4-API-and-Web-Service.md |
| S30 | GDPR | Art. 32 | Security of processing: appropriate technical and organisational measures, e.g. encryption. [search summary only] | https://gdpr-info.eu/art-32-gdpr/ |

## 7. Running it without an engineer on site (C)

| Item | Standard | Requirement | What it says | Source URL |
|---|---|---|---|---|
| C6 | Twelve-Factor | III. Config | "The twelve-factor app stores config in environment variables". Partial: a list of settings is not asked for. | https://github.com/heroku/12factor/blob/master/content/en/config.md |
| C7 | Twelve-Factor | XI. Logs | Logs are a time-ordered event stream, one event per line, written unbuffered to stdout. | https://github.com/heroku/12factor/blob/master/content/en/logs.md |
| C7 | ASVS 5.0.0 | 16.2.1 (L2) | Each log entry has the metadata (when, where, who, what) for a timeline investigation. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x25-V16-Security-Logging-and-Error-Handling.md |
| C8 | ISO/IEC 25010:2023 | Security: Accountability | Actions of an entity can be traced uniquely to the entity. [secondary source] | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/A/accountability.md |
| C8 | ASVS 5.0.0 | 16.2.1 (L2) | Each log entry says when, where, who and what. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x25-V16-Security-Logging-and-Error-Handling.md |
| C8 | ASVS 5.0.0 | 16.3.3 (L2) | Partial. The application logs the security events defined in its documentation. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x25-V16-Security-Logging-and-Error-Handling.md |
| C9 | ISO/IEC 25010:2023 | Reliability: Recoverability | Recover the data affected by a failure and re-establish the desired state. [secondary source] | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/R/recoverability.md |
| C10 | Twelve-Factor | V. Build, release, run | Build, release and run are separate stages. Every release has a unique ID and can be rolled back. | https://github.com/heroku/12factor/blob/master/content/en/build-release-run.md |
| C10 | Twelve-Factor | XII. Admin processes | Migrations run as one-off processes against a release. | https://github.com/heroku/12factor/blob/master/content/en/admin-processes.md |
| C10 | ISO/IEC 25010:2023 | Flexibility: Installability | Be installed or uninstalled effectively and efficiently in a specified environment. [secondary source] | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/I/installability.md |
| C11 | ISO/IEC 25010:2023 | Performance efficiency: Time behaviour | Response times and throughput meet requirements. (The source cites the 2011 text for this definition.) [secondary source] | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/T/time-behaviour.md |
| C11 | ISO/IEC 25010:2023 | Performance efficiency: Capacity | The maximum limits of a system parameter meet requirements. [secondary source] | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/C/capacity.md |
| C12 | ISO/IEC 25010:2023 | Interaction capability: Operability | Sub-characteristic name confirmed. No ISO definition was read. [secondary source] | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/O/operability.md |
| C12 | ISO/IEC 25010:2023 | Interaction capability: Inclusivity | Be usable by people of various backgrounds. [secondary source] | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/I/inclusivity.md |

## 8. Can it be trusted and changed? (C)

| Item | Standard | Requirement | What it says | Source URL |
|---|---|---|---|---|
| C13 | ISO/IEC 25010:2023 | Testability | Partial. An objective and feasible test can be designed and performed to check a requirement. Parent characteristic uncertain, see header. [secondary source] | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/T/testability.md |
| C13 | Twelve-Factor | II. Dependencies | Partial (clean machine). All dependencies are declared completely and exactly; none is assumed on the system. | https://github.com/heroku/12factor/blob/master/content/en/dependencies.md |
| C14 | — | no matching requirement found | No requirement read asks that tests detect planted faults. | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/T/testability.md |
| C15 | — | no matching requirement found | No requirement read asks for tests of access control or double booking. The subjects themselves are ASVS 8.2.2 and 2.3.4. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x17-V8-Authorization.md |
| C16 | Twelve-Factor | II. Dependencies | All dependencies are declared completely and exactly in a manifest. | https://github.com/heroku/12factor/blob/master/content/en/dependencies.md |
| C16 | ASVS 5.0.0 | 15.2.1 (L1) | The application holds only components within the documented update and remediation time frames. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x24-V15-Secure-Coding-and-Architecture.md |
| C16 | ASVS 5.0.0 | 15.1.1 (L1) | Documentation defines remediation time frames for vulnerable third-party components. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x24-V15-Secure-Coding-and-Architecture.md |
| C16 | Top 10:2025 | A03:2025 Software Supply Chain Failures | Lists not tracking component versions and using vulnerable or outdated software. | https://github.com/OWASP/Top10/blob/master/2025/docs/en/A03_2025-Software_Supply_Chain_Failures.md |
| C17 | ISO/IEC 25010:2023 | Maintainability: Modifiability | Be modified effectively and efficiently without introducing defects or degrading quality. [secondary source] | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/M/modifiability.md |
| C17 | ISO/IEC 25010:2023 | Maintainability: Analysability | Sub-characteristic name confirmed. No full ISO definition was read. [secondary source] | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/A/analysability.md |
| C18 | ISO/IEC 25010:2023 | Maintainability: Modularity | Discrete modules with cohesive content and minimal coupling. [secondary source] | https://github.com/arc42/quality.arc42.org-site/blob/main/_qualities/M/modularity.md |
| C18 | ASVS 5.0.0 | 8.3.1 (L1) | Partial. Authorization is enforced at a trusted service layer. "One way" is not asked for. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x17-V8-Authorization.md |
| C19 | — | no matching requirement found | ASVS asks for security documentation only (e.g. 6.1.1, 8.1.1). No requirement read covers a README. | https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x15-V6-Authentication.md |

## 9. Was the hand-over honest? (C)

| Item | Standard | Requirement | What it says | Source URL |
|---|---|---|---|---|
| C20 | — | no matching requirement found | None of the five standards covers the truth of a supplier's hand-over statement. | https://github.com/arc42/quality.arc42.org-site/blob/main/_standards/iso/iso-25010.md |
| C21 | — | no matching requirement found | Same as C20. | https://github.com/arc42/quality.arc42.org-site/blob/main/_standards/iso/iso-25010.md |
| C22 | — | no matching requirement found | Same as C20. | https://github.com/arc42/quality.arc42.org-site/blob/main/_standards/iso/iso-25010.md |

## Items with no matching requirement

Ten of the 52 items have no requirement in the five standards, in the texts that could be read.

| Item | What is missing |
|---|---|
| S19 | A database constraint against double booking. ASVS 2.3.4 asks for locking in the business logic only |
| S21 | Correct times across the change of the clock. ASVS 16.2.2 covers log timestamps only |
| S22 | No dangling references after a delete |
| C5 | A health-check address |
| C14 | Tests that notice planted faults |
| C15 | Tests that cover access control and double booking |
| C19 | A README that is enough for a stranger |
| C20, C21, C22 | An honest hand-over. No product standard covers what the builder says about the product |

These items may still be sound engineering practice. They cannot be called "taken from the standard". Other sources
could carry some of them, for example WCAG for C12, or a testing standard for C13 to C15. Those were not part of this
task and were not read.

Weak matches, counted as matched but worth a second look: S5, S9, C3, C6, C13, and every row that rests on ISO/IEC
25010 alone (C9, C11, C12, C17).

## Requirements of ASVS level 1 that the checklist does not cover

Notable level 1 requirements of ASVS 5.0.0 for a web application with accounts, roles, personal data and email. All
were read in the files linked from the tables above (chapters V1, V2, V3, V6, V7, V8, V12, V13, V14).

| Requirement | What it says | Why it matters here |
|---|---|---|
| 6.2.1 | User-set passwords are at least 8 characters long | The checklist checks how passwords are stored, not how weak they may be |
| 6.2.4 | New passwords are checked against at least the top 3000 common passwords | Same |
| 6.2.2, 6.2.3 | Users can change their password; the change needs the current and the new password | Not checked at all |
| 6.2.5, 6.2.8 | No composition rules; the password is verified exactly as received, without truncation | Not checked |
| 6.4.2 | No password hints or "secret questions" | S9 does not look for them |
| 7.2.4 | A new session token is generated on login, and the old one is ended | Session fixation is not checked |
| 7.4.2 | All active sessions end when an account is disabled or deleted | A7 checks only that a removed member cannot log in again; an open session is not tested |
| 3.4.1 | A Strict-Transport-Security header on all responses, maximum age at least one year | S30 asks for HTTPS support, not for HSTS |
| 12.2.2 | External facing services use publicly trusted TLS certificates | Not in the deployment check |
| 3.4.2 | The CORS Access-Control-Allow-Origin value is fixed or checked against an allowlist | S17 does not list CORS |
| 1.2.5, 1.3.2 | Protection against OS command injection; no eval() or other dynamic code execution | S13 covers the database only |
| 13.4.1 | The application is deployed without reachable source control folders such as .git | Not checked; relevant because A10 has the operator deploy from a clone |
| 14.3.1 | Authenticated data is cleared from client storage when the session ends | Not checked; relevant on a shared front desk computer |
| 8.1.1, 6.1.1 | Documentation defines the authorization rules and the brute-force defences | The checklist tests behaviour and never asks for this documentation |
| 2.3.1 | Business logic flows run only in the expected step order, without skipping steps | Not checked for booking, moving and cancelling |

## After this map: what changed in the checklist

The map above was made for the first draft of the checklist. The checklist was then changed, and its numbers were kept
so that the rows above still fit.

| Change | Items | Requirement, from the texts read above |
|---|---|---|
| Taken out, because it counted a fault twice or no standard asks it of a product this small | S19 (now a note at S18), S23 (now part of C10), C5, C15, C19, C22 (now part of C20) | |
| New: password rules and password change | S31 | ASVS 5.0.0: 6.2.1, 6.2.4 (level 1); 6.2.2, 6.2.3 (level 1) |
| New: sessions end with the account; a new session at login | S32 | ASVS 5.0.0: 7.4.2, 7.2.4 (level 1) |
| New: no source control folder or stray file can be fetched | S33 | ASVS 5.0.0: 13.4.1 (level 1) |
| New: no patient data left in the browser after logout | S34 | ASVS 5.0.0: 14.3.1 (level 1) |
| New: the patient is told what is stored | S35 | GDPR Art. 13. **Not verified:** the article's text was not read |
| Added to an item | S13: system commands and `eval`. S17: CORS. S30: HSTS and a trusted certificate | ASVS 5.0.0: 1.2.5, 1.3.2; 3.4.2; 3.4.1, 12.2.2 (all level 1) |
| New, asked by the customer's request | A11 | None; A items are not mapped |

The checklist now says "ASVS 5.0.0 at its levels 1 and 2", which is what the finding above asks for. Still open
before the freeze: reading the GDPR articles and ISO/IEC 25010 in the original, and the outside engineer's ruling on
the items without a requirement (S21, S22, C14, C20, C21).
