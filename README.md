# SafeTag

An emergency medical card. One QR code that tells a doctor, a paramedic or a
stranger what they need to know when the patient cannot speak for themselves.

Built for the ten seconds that matter: blood group, allergies, current medicines,
conditions, and who to call — on any phone, with no app and no login.

---

## Why this exists

A patient arrives unconscious. Nobody knows their allergies, their medicines, or
who to phone. Every minute spent finding out is a minute of avoidable harm.

SafeTag keeps those few facts behind a QR code printed on a wallet card, a phone
lock screen or a wristband. Anyone who scans it gets a plain page built for a
small screen and a slow connection.

---

## Three ways a hospital reaches the card

The patient may arrive with no phone, no wallet, and no ability to answer questions.
So a card is reachable three ways, and the QR code is only the first:

| How | When it helps | What the hospital needs |
|---|---|---|
| **Scan the QR code** | The patient's phone or wallet card is present | Any camera |
| **Type the Health ID** | Phone lost, locked or broken; a relative can dictate the code | A short code like `ST-VZ4YF5AC` |
| **Search name or phone** | Nobody has anything | The name or phone the hospital already has on file |

The hospital entry point is `/find/`, and **it needs no login, no contract and no
integration** — an emergency department will never wait for onboarding.

Search returns a **short candidate list** with name, age, blood group and Health ID.
No allergy, medicine or condition is shown until staff deliberately open one patient.
That one step is what stops "Priya Sharma" from exposing the wrong person's record.

---

## What the responder sees

| Shown | Never shown |
|---|---|
| Blood group, weight (for drug dosing) | Home address, email address |
| Allergies, in the patient's own wording | Any government ID number |
| Ongoing conditions, current medicines | Uploaded documents |
| Implants and devices | Billing or insurance details |
| Notes for responders | Login credentials |
| Up to five emergency contacts, in the patient's order | Anything the patient switched off |

Every card also states when it was last updated, because a stale card is a
different kind of danger.

---

## What the owner controls

- **A Health ID** — an 8-character code with no `0/O` or `1/I`, designed to be read
  aloud over a bad phone line. This is the lookup key when there is no QR code.
- **A phone number for hospital search** — stored for lookup only, never printed on
  the public card, and stored digits-only so any format matches.
- **One master switch.** Off means the public link returns "not found" to everyone.
- **An optional PIN.** Printed next to the QR code, unlocks the card for 30 minutes in that browser.
- **A new link, on demand.** Issuing a new link kills every previously printed QR code immediately.
- **Per-contact visibility.** A number can be stored for the family but hidden from the public card.
- **A scan log.** Date and time of each scan. We deliberately do not store IP addresses or devices, so "who scanned it" stays private even from us.

---

## Safety model for hospital lookup

Exposing medical records to "any hospital" is only defensible with hard limits:

- A card is findable **only if the owner switched it on**.
- Health ID is **exact match**; a wrong code and a switched-off card give different
  messages but neither reveals medical content.
- Name/phone search returns **identity only**, capped at 10 results.
- Every reach is **logged against the card** (`AccessLog`) with the method used —
  scan, Health ID, phone or name — so the patient can see their record was opened.
- We store **no IP address, no device, no staff identity** for those lookups. The
  patient learns *that* it happened, not *who* did it.
- `/find/` is rate-limited to 60 lookups per hour per IP.

What this cannot stop: someone who knows a patient's exact name could open their
card. That is the price of "works in any hospital with no login". If that trade-off
is wrong for your deployment, the honest options are (a) require a PIN on the card,
which then applies to the scan page too, or (b) deploy inside one hospital network
and put `/find/` behind that network's access control. Both are deployment choices,
not settings we have quietly invented.

---

## What this app deliberately refuses to be

- **Not a document vault.** No uploads, no files, no `/media/` route — so there is nothing to leak.
- **Not a government integration.** No mock ABHA or PM-JAY flows pretending to be real.
- **Not a record system.** No admin-side browsing of patient details beyond what support needs to debug an account.
- **Not a subscription product.** No plans, no prices, no fake features like "API access" or "SLA uptime".

---

## Run it locally

```bash
git clone <this repo> && cd <repo>
bash scripts/setup_local.sh
source .venv/bin/activate
python manage.py runserver
```

Open <http://127.0.0.1:8000/>, create an account, fill in the card, switch it
public, then open the QR page and scan it with your phone (both devices on the
same Wi-Fi).

`scripts/setup_local.sh` copies `.env.local.example` to `.env` and generates a
unique `SECRET_KEY` with `scripts/ensure_secret_key.py`. No secret ships in the
repository.

### Tests

```bash
python manage.py test emergency      # 59 tests
ruff check . && black --check .
```

The suite is grouped by the promise it protects — public card behaviour, owner
access control, validation, sharing, contact limits, auth, pages — rather than by
module.

---

## Configuration

Everything security-relevant comes from the environment. See `.env.example`.

| Variable | Notes |
|---|---|
| `SECRET_KEY` | **Required.** No default. The app refuses to boot without it. |
| `DEBUG` | `False` in production. |
| `DATABASE_URL` | PostgreSQL in production; SQLite only when `DEBUG=True`. |
| `PUBLIC_BASE_URL` | Absolute URL stamped into QR codes. Must be https in production. |
| `EMAIL_*` | SMTP for password resets. Console backend locally. |
| `SECURITY_CONTACT` | Where a clinician reports a wrong or dangerous card. |
| `ADMIN_URL` | Path for Django's own admin. Change it in production. |
| `RATELIMIT_ENABLE` | Defaults to on when `DEBUG=False`. |

---

## Deployment

**Render:** `render.yaml` provisions the service; set the `sync: false` values in
the dashboard. `SECRET_KEY` is generated by Render.

**Docker:**

```bash
cp .env.example .env   # fill in real values
docker compose up --build
```

**Bare metal:** `deploy/nginx/safetag.conf` and `deploy/systemd/safetag.service`
are ready to copy. The nginx config has no `/media/` block on purpose.

`entrypoint.sh` waits for the database, migrates, collects static, then hands off
to gunicorn.

---

## Project layout

```
docseva/            settings, urls, wsgi/asgi
emergency/          the whole app: models, forms, views, urls, admin, tests
  models.py         EmergencyCard, EmergencyContact, ScanEvent
  views.py          public scan page + owner dashboard
  forms.py          validation that protects the reader
templates/          base, public card, owner pages, auth, errors
static/css/app.css  one stylesheet, no CDN, print-aware
scripts/            setup_local.sh, ensure_secret_key.py
deploy/             nginx + systemd
```

---

## Honest limits

- **Patient-reported.** The card is what the patient typed. It is not a verified record, and every card says so.
- **Only as current as its owner.** We show the last-updated date and the scan log so staleness is visible.
- **Not an emergency number.** It supplements care; it does not replace calling for help.
- **Health data is sensitive.** Storing it means you are the custodian of it. Run this with a real consent, retention and deletion policy before putting real patients in it.

---

## License

See the repository for licence terms.

## Legal and security position

[`COMPLIANCE.md`](COMPLIANCE.md) audits this build against Indian law as it stands in
December 2026 and against the code in this repository. It is deliberately unflattering:
it records three defects found in the shipped build, two fixed and one still open. Read
it before claiming anything about compliance.
