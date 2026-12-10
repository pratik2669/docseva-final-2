# SafeTag: what actually holds up

An honest audit of the emergency medical card against Indian law today, against how
hospitals actually work, and against the code in this repository.

Written 10 December 2026. Every date and section number below was checked against a
current source, listed at the end. Where the answer is "this does not work yet", it
says so.

---

## The short version

| Question | Answer |
| --- | --- |
| Can SafeTag legally show a stranger a patient's medical data in an emergency? | **Yes** — DPDP Act s.7(f), no consent needed. |
| Does that make everything else go away? | **No.** Consent is the only thing s.7(f) removes. Security, breach notice, accuracy, grievance and erasure duties all still apply. |
| Is the law enforceable yet? | **Partly.** CERT-In directions apply **now**. DPDP's substantive rules bite **13 May 2027**. |
| Is SafeTag a medical device? | **No**, and it must stay that way — the moment it recommends treatment, it becomes a Class A–D device under MDR 2017. |
| Does it work in a real casualty ward? | **Only if someone already knows the patient has a card.** That is a distribution problem, not a software problem, and no amount of code fixes it. |
| Is the current build secure enough to operate? | **Not yet.** Three defects were found in this audit. Two are fixed, one needs a product decision. |

---

## 1. The legal position, precisely

### 1.1 Emergency processing is permitted without consent

DPDP Act 2023, **section 7(f)**, permits a data fiduciary to process personal data
without consent when it is *"for responding to a medical emergency involving a threat
to the life or immediate threat to the health of the Data Principal."*

A responder opening a card in a casualty ward is squarely inside this. So is a hospital
looking up an unconscious patient by Health ID. This is the single strongest thing
SafeTag has going for it legally, and it is why the product is viable at all.

**What s.7(f) does not do.** It replaces consent and nothing else. A "legitimate use"
still carries every other obligation in Chapter II:

- **s.8(1)** — the data must be accurate. A card with a stale allergy list is the
  fiduciary's problem, not the patient's.
- **s.8(5)** — reasonable security safeguards. Breach here is the ₹250 crore tier.
- **s.8(6)** — notify the Data Protection Board and affected individuals of a breach.
- **s.8(7)** — erase when the purpose is served.
- **s.13** — grievance redressal. Failure is a separate penalty.

Two consequences people get wrong:

1. **Purpose limitation is strict.** Data read during an emergency cannot be reused for
   anything else — not for insurance, not for research, not for analytics. SafeTag must
   never log what was read for a secondary purpose.
2. **India has no special category for health data.** Unlike GDPR Article 9, DPDP does
   not treat medical data as a higher tier requiring explicit consent. Health data sits
   in the same bucket as everything else. This is narrower protection than Europeans
   assume, and it means the *quality* of care depends on the operator's own ethics, not
   on a statutory classification.

### 1.2 When the rules actually start to bite

DPDP Rules 2025 (G.S.R. 846(E), notified 13 November 2025) phase in:

| Date | What becomes enforceable |
| --- | --- |
| **13 Nov 2025** | Rules 1, 2, 17–21 — definitions, the Board's own machinery |
| **13 Nov 2026** | Rule 4 — consent managers |
| **13 May 2027** | **Rules 3, 5–16, 22, 23** — notice, consent, security, breach reporting, grievance, erasure |

So on the day this document is written, a SafeTag operator is **not** yet exposed to the
full DPDP duty set. That is a reason to build correctly, not a reason to relax: penalties
attach to behaviour, and the behaviour that will be judged is the behaviour that existed
before the deadline.

Note one rule that does **not** apply: Rule 8's three-year inactivity deletion obligation
covers only large e-commerce, gaming and social platforms. A health card is not in that
list. Do not claim it as a feature.

### 1.3 CERT-In applies today, with no size threshold

The CERT-In directions under s.70B(7) of the IT Act (No. 20(3)/2022, in force since
late June 2022) are live **now** and apply to every organisation, however small:

- Report any of 20 listed incident types — **including data breach** — within
  **six hours** of noticing it.
- Keep system logs for **180 days**, stored **within India**.
- Sync to NTP, and name a point of contact.

Penalty is up to one year imprisonment or ₹1 lakh. Low in money, high in exposure: this
is a criminal provision, and six hours is not a window a small team meets by accident.
It requires a written runbook and a named person who can be woken up.

### 1.4 It is not a medical device — as long as it stays boring

CDSCO's final software-as-a-medical-device guidance (circular of 21 July 2026) explicitly
excludes *"tools that only transfer, store, convert or search data"*, along with HIS/CIS
and generic wellness software.

SafeTag stores and displays data. That is the whole of it, and it is deliberate. Two
things would drag it into MDR 2017 licensing, Class A through D:

- **Triage or severity advice** — "this patient needs a trauma bay", "give epinephrine".
- **Any recommendation or interpretation** — dosing, diagnosis, risk scores.

This is a hard constraint on the roadmap, not a footnote. The moment a product person
adds "AI suggestion" to the card, the regulatory cost multiplies and the app is no longer
a card.

---

## 2. Where it does not work in practice

Legality and utility are different questions. These are the utility problems, ranked by
how much they undercut the product.

### 2.1 Distribution is the entire product, and it is unsolved

A card only helps if the responder knows the patient has one. In a real casualty
admission the sequence is: patient arrives unconscious, no phone, no wallet, no
relatives. The registrar is not going to guess a name in a database they have never
heard of.

SafeTag therefore only functions if the card is **on the body** — a bracelet, a wallet
card, a phone lock-screen sticker — and the responder recognises the mark. That means:

- Physical manufacture, which this repository does not do.
- A visual identity a paramedic recognises at a glance, which takes years and a training
  programme, not a landing page.
- Coverage, which only reaches usefulness at meaningful penetration in a given city.

**Until a responder recognises the branding, the software is invisible.** Every feature
added before that point is decoration. This is the single most important limitation and
it cannot be fixed in code.

### 2.2 No offline path

The card is served over HTTP. Network dead zones, basement casualty wards, overloaded
hospital Wi-Fi and a dead battery all defeat it. A printed card carries the facts in
text, which is the real fallback — so the printed card is not a nice-to-have, it is the
only version that always works. Any claim that SafeTag is "always available" is false.

### 2.3 Rate limiting assumes one patient per IP

The lookup page allows 60 requests per hour per IP. An Indian hospital typically presents
one NAT address for hundreds of staff. One registrar working a busy shift, plus a few
colleagues, will exhaust that and start seeing 429s — while an attacker with a botnet
sees no limit at all. IP-based limiting is protecting the wrong side. A better design is
per-session, per-account (for staff who sign in) and anomaly detection, but there is no
staff login today, so this is a real architectural gap.

### 2.4 Storage is plaintext at rest

Data is encrypted in transit and passwords are hashed, but the medical fields sit in
plaintext columns. Anyone with a database dump — a leaked backup, a misconfigured S3
bucket, a stolen laptop — reads the whole thing. For a record set that includes HIV
status and pregnancy, that is the breach that triggers both the six-hour CERT-In clock
and the ₹250 crore DPDP tier. **Not fixed; listed below as a deployment obligation.**

### 2.5 There is no clinician in the loop

Nothing on a card is verified by a doctor. A patient can write "no allergies" while
carrying a documented penicillin anaphylaxis, or type the wrong blood group. A responder
has no way to tell a self-reported fact from a verified one. Today the card is a
statement by the patient, and it should be labelled as one — a half-remembered fact
presented with the visual authority of a medical record is worse than no card.

### 2.6 Health IDs have no checksum

`ST-G8UYQV4M` is 8 characters from a 32-character alphabet. A typo produces a valid-looking
ID that silently returns "not found", and the registrar cannot tell "I mistyped" from
"this person has no card". A check digit would fix this cheaply.

---

## 3. What this audit found in the code

The point of an audit is to find something. These are real defects in the shipped build,
not hypothetical risks.

### 3.1 CRITICAL — a PIN makes the card unreachable in the emergency it exists for

`_is_unlocked()` gates **both** `/c/<token>/` and the `/find/` Health-ID path. A card whose
owner set a PIN cannot be opened by a responder who does not know it. In the exact
scenario the product was built for — an unconscious patient — the PIN turns the card into
a dead end.

This is a design contradiction, not a bug to patch quietly. The options:

1. **Remove the PIN entirely.** The link is already a 128-bit secret; a PIN adds nothing
   an attacker cannot get by other means, and costs the emergency use case.
2. **Let the PIN gate only *editing*, never *viewing*.** Sensible, but then the PIN is an
   account feature, not a card feature, and should be described that way.
3. **Let a PIN-protected card open on the emergency path, with the unlock logged.** Keeps
   the feeling of control, keeps the card usable.

**Status: not yet fixed — needs the product decision above.** This is the highest-priority
open item in the repository.

### 3.2 HIGH — a name alone could be searched, exposing who holds a card

`search_candidates()` accepted a name on its own, so `"sharma"` listed every matching card
holder with age and blood group. DPDP s.7(f) covers processing *to respond to an emergency*;
enumerating a patient population is not that, and names in India are heavily repeated, so
the search was less a lookup than a directory.

**Fixed in this commit.** A search now requires the Health ID or a phone number the
searcher already holds. Name becomes an optional narrowing filter. 60 tests pass, including
three new ones asserting that a name alone is refused.

### 3.3 HIGH — no age gate, no consent record, no erasure flow

The signup form had a single checkbox and stored nothing about it. There was no proof of
*what* a user agreed to, no date-of-birth check (DPDP treats under-18s as children
requiring **verifiable parental consent**), and no way to delete a card without emailing
support.

**Fixed in this commit:**

- `ConsentRecord` model storing notice version, purpose and timestamp.
- A plain-language privacy notice at `/privacy/`, versioned, linked from signup.
- Date of birth collected at signup, carried to the card.
- Under-18 signup **refused**, with an explicit message that verifiable parental consent
  is not yet built. Refusing is honest; a checkbox pretending to be parental verification
  is not.
- `/card/delete/` and `/account/delete/` for genuine erasure, both requiring the username
  to be typed.
- `purge_access_logs` management command enforcing a 365-day retention window (CERT-In
  needs ≥180 days; DPDP says no longer than necessary).

### 3.4 HIGH — no breach runbook

The six-hour CERT-In clock and the DPDP Board notification have no implementation: no
incident contact, no template, no defined decision-maker. A runbook can be prose, but it
must exist before an incident, not during one. See §5.

### 3.5 MEDIUM — impersonation by registration

Anyone can register a card as "Priya Sharma" with a plausible blood group. A hospital
searching that name may open an impostor's card. Phone-required search raises the bar
(the attacker must also know the victim's number) but does not eliminate it. The stronger
fix is a verified badge on cards that went through a hospital or clinic, which is a
partnership feature, not a code change.

### 3.6 LOWER — no MFA, no per-hospital accounts, no audit of *who* looked

MFA is absent; the threat model is a stolen password on a card that is usually public
anyway, so this is proportionate for now. Access logs record that *a card was opened*,
never who opened it — a deliberate privacy choice that also means an insider browsing
records would leave no trace of identity.

---

## 4. What is genuinely good

Worth stating so the rest is credible:

- Responders need no account, no app, no JavaScript. One HTTP GET.
- `Cache-Control: no-store` plus `X-Robots-Tag: noindex` plus a disallow rule — cards do
  not end up in search engines or shared caches.
- Only treatment-relevant fields are public. Phone is lookup-only. No address, no email,
  no ID documents.
- Cards cannot go public without at least one clinical fact, so a bare profile cannot leak.
- Logs store no IP and no user agent — a strong privacy choice most systems get wrong.
- Access logging is visible to the patient, which creates accountability without surveillance.
- No third-party analytics, fonts or CDNs on the card page. Nothing phones home.
- Rate limiting, CSRF, clickjacking and HSTS headers are already configured.

---

## 5. Before operating this for real

Legal and operational, in order. None of these are code.

1. **Name a grievance officer and publish the contact.** DPDP Rule 9; a form field
   (`GRIEVANCE_OFFICER`) now exists in settings.
2. **Write the incident runbook** with a named person reachable at 3 a.m. Six hours is
   the whole budget for detecting, deciding and reporting to CERT-In.
3. **Encrypt at rest.** Postgres with TDE, or application-level encryption for the
   medical columns, or at minimum encrypted volumes with key management. The card fields
   are the sensitive part.
4. **Sign a data-processing agreement with the hosting provider** and confirm data stays
   in India — CERT-In requires logs in-country, and DPDP cross-border transfer is
   restricted to notified countries.
5. **Store consent evidence** — done in code; the operator's job is to not delete it.
6. **Do not add triage, dosing or severity advice** without a CDSCO classification review.
7. **Decide the PIN question** (§3.1) before any public launch.

---

## 6. Residual risk the operator is accepting

Being explicit, because "acknowledged risk" and "unknown risk" behave differently in an
incident review:

- A stale card can cause harm through wrong allergy or blood-group data. The platform
  cannot detect staleness; the patient is responsible for updates.
- A printed card can be photographed by anyone who sees it. Paper is not access-controlled.
- Emergency access is unauthenticated by design. That is the trade that makes the product
  work, and it is also its largest attack surface.
- Anyone who learns a Health ID or phone number can identify a cardholder. Search reveals
  existence and identity, never content.
- A determined attacker with a valid link sees a full card. Links are shareable by nature.

---

## Sources

- DPDP Act 2023, s.7(f), s.8, s.13 — legitimate use for medical emergencies.
- DPDP Rules 2025, G.S.R. 846(E), 13 Nov 2025 — phase dates; Rule 3 notice, Rule 7 breach,
  Rule 8 (inapplicable), Rule 9 grievance; 72-hour detailed breach report.
- CERT-In Directions No. 20(3)/2022 under s.70B(7) IT Act — six-hour reporting, 180-day
  logs in India. Applicable now, no size threshold.
- CDSCO software-as-medical-device guidance, circular 21 July 2026 — data-display tools
  excluded from MDR 2017.
