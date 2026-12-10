# docseva

This repository is empty by decision, not by accident.

The project was an emergency medical card — scan a QR code or type a Health ID and a
responder sees blood group, allergies and medicines without logging in. The build worked
and the hospital lookup path was tested end to end. It was scrapped in December 2026
after an audit against Indian law and against how casualty wards actually operate.

The two findings that ended it:

1. **A card only helps if the responder already knows it exists.** An unconscious patient
   arrives with no phone, no wallet and no relatives. If the doctor does not recognise the
   bracelet, the app is invisible. That is a physical-distribution and training problem
   measured in years, not a feature that can be coded.

2. **The access model could not be made both safe and useful.** Emergency access had to be
   open to anyone holding a link, a Health ID or a phone number — which is what made it
   work, and also meant anyone could identify a cardholder, and a PIN could lock out the
   very patient the card existed for.

Supporting problems: plaintext storage of medical data, no clinician verification of card
contents, no offline path, and CERT-In's six-hour breach-reporting duty applying to a
project with no on-call rota.

Kept for the record: the design ran on Django, served the card as one unauthenticated GET
with no JavaScript, `Cache-Control: no-store` and noindex headers, published only
treatment-relevant fields, and stored no IP address or user agent in its access log.

The code is in the git history before this commit if it is ever worth revisiting — with
the understanding that the distribution problem, not the software, is what sank it.
