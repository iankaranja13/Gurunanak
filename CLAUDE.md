# Kamilisha — rules for every Claude session on this repo

Kamilisha is a small standalone hospital system for Guru Nanak Hospital (hackathon build).
Source of truth for scope: `docs/Kamilisha-Team-Solution-Proposal.pdf`. Who owns what: `docs/Kamilisha-Team-Roles.pdf`.

## Stack (do not change)
Django 5.2 · HTMX · Alpine · Tailwind (browser build) · SQLite · Lucide icons.
No React, no npm, no Docker, no Redis, no CDN links. Every asset is in `static/vendor/`. The app must work offline.
Python libs allowed: `rapidfuzz`, `jellyfish`. Ask Nelson before adding anything to `requirements.txt`.

## Hard rules
1. **Models are frozen.** Never edit any `models.py` or create migrations. Need a field? Ask Nelson.
2. **Stay in your app.** Put code only in the app you own (see CONTRIBUTING.md). Don't edit another owner's files; call their functions.
3. **Permissions on the server.** Every view has `@role_required(...)` from `core.permissions`. Use `core.roles.Role`, never role strings.
4. **Reception never sees diagnoses or results** — not in pages, search results, banners or HTMX partials. Check `can_see_clinical(user)` (or `{{ can_see_clinical }}` in templates).
5. **Flag, never merge.** Never delete or overwrite patient records. Links go through `identity.PersonLink`.
6. **Audit everything** that changes state: `from core.audit import log; log(request.user, "<app>.<verb>", obj=..., **details)`.
7. **Wording:** open items and escalations say "…, please verify" (`templates/partials/please_verify.html`), never "care was missed".
8. **Nothing invented.** Visit-note drafts only rearrange what the clinician typed. Claude features are off unless `core.settings_store.get("claude.enabled")`.
9. **Tunable rules** (rest hours, weekly cap, band thresholds, stale windows) come from `core.settings_store.get(key)`, never hardcoded numbers.
10. **Hiding a broken screen:** set `enabled=False` in that app's `nav.py`. Don't delete the view.

## Where things go
```
<app>/models.py          FROZEN (Nelson)
<app>/views.py           thin views; replace the placeholder() calls
<app>/urls.py            your routes (app_name = "<app>"; reverse as "<app>:<name>")
<app>/nav.py             sidebar entries for your screens
<app>/services.py        create/update logic that touches the DB
<app>/<engine>.py        pure logic (resolver.py, cover.py, terms.py, notes.py, checks.py, keywords.py)
<app>/forms.py           Django forms
<app>/templates/<app>/   pages: <screen>.html ; HTMX fragments: _<fragment>.html
<app>/tests/test_*.py    tests for your app
templates/base.html      shell (Nelson) — extend it: {% extends "base.html" %}{% block content %}…{% endblock %}
templates/partials/      shared bits (banner, sidebar, please_verify)
core/                    auth, roles, audit, settings, nav, timers (Nelson)
```

## Conventions
- Templates: Tailwind classes; brand colours `bg-brand`, `text-brand`, `bg-brand-azure`, `bg-brand-gold`, `text-alert`.
- Icons: `<i data-lucide="icon-name" class="size-4" aria-hidden="true"></i>` (re-rendered after HTMX swaps automatically).
- HTMX: return a fragment template (`_name.html`) when `request.headers.get("HX-Request")`. CSRF header is already set on `<body>`.
- Phones are stored as `2547xxxxxxxx` — always pass input through `identity.resolver.normalise_phone()`.
- New patients only via `identity.services.create_patient()` (gives the GNH-YYYY-XXXX ID).
- Type hints on function signatures. Frozen dataclasses for engine results.

## Commands
```
make setup      # venv + deps + migrate + demo data
make run        # http://127.0.0.1:8000  (password for every demo user: kamilisha)
make reset      # wipe and reload the demo
make test
```
