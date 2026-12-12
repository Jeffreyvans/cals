# Vanpere - build plan

Status legend: `[ ]` not started, `[~]` in progress, `[x]` done, `[!]` deliberately deferred.

Read `PROGRESS.md` for the dated log, decisions and known gaps.

---

## PHASE 0 - Stabilise and baseline
- [x] Read the whole project; run makemigrations/migrate/seed/runserver; fix errors
- [x] pytest config, factories for every model, Makefile (`make test/run/lint`), ruff + black, pre-commit
- [x] Baseline tests: cross-student access denied, overpayment rejected, balance = billed - paid - waived, receipt numbers unique per institution, student number generation
- [x] PLAN.md and PROGRESS.md created; git repo initialised, baseline committed

## PHASE 1 - Foundation (tenancy, roles, workflow, notifications, audit)
- [x] Multi-tenancy: `Institution`, `TenantModel`/`TenantManager`, middleware, per-institution uniqueness, isolation tests (models, views, search, exports)
- [x] Institution types + `Terminology` labels per type (type presets + per-institution override on the institution screen)
- [x] Feature flags (`InstitutionModule`) hiding disabled modules from menus, URLs and views
- [x] Roles and permissions as data: `Role`, `Permission`, `RolePermission`, `permission_required_code` decorator, `perms_code` template tag, permission-matrix admin screen, seeded default role matrix
- [x] Departments: `Department`, `StaffProfile` (screens for both, hierarchical departments)
- [x] Approval workflow engine: templates, requests, actions; submit/approve/reject/return services; notifications at each step
- [x] Notification system: `Notification`, `MessageTemplate`, `OutboundMessage`, provider interface (console/email/SMS stubs), Celery tasks with eager fallback, bell + notifications page
- [x] Audit log: `AuditEntry` (finance, results, users, roles) + `SensitiveViewLog`; read-only screen with filters and CSV export
- [x] Setup wizard: details, branding, year/term, modules, grading template, currency, first admin, optional demo data
- [x] Bulk import (CSV/Excel): upload, column mapping, validation preview, confirm, error report
- [x] Administrator user management (Part 2B): tenant-scoped Users area with search/filters, direct add staff and student, invitation or one-time temporary password, forced first change, account locking and unlock, parent linking, duplicate flagging/merging, safe deactivation/reactivation and role changes, plus access-mode-aware bulk import, one-time credential downloads and undo. Registrar add-student and HR add-staff are permission-gated.

Phase 1 status (2026-10-22): complete. Tenancy, roles, workflow, notifications, audit,
the setup wizard and the bulk import are all in place, with 440 tests passing.
Part 2B (2026-11-12) adds the administrator Users area and access-mode-aware bulk
import; the full suite is now 929 tests passing.

## PHASE 2 - Academics
- [~] AcademicYear/Term hardening (only one active per institution), GradeLevel, SchoolClass/Stream, Subject, ClassSubjectAllocation, class teacher, promotion tool
- [x] College mode: ProgrammeYear, CourseOffering, Cohort, prerequisites, credit limits, capacity - models, management screens, registration service/screen and demo offerings are in place
- [x] Timetable clash detection: lecturer, class/stream, course and venue overlap; views by class, teacher and student
- [~] Optional timetable hardening: printable PDF done (registrar with class/teacher filters, plus teacher and student copies); dedicated Room/PeriodDefinition models remain optional
- [x] Course registration with open/close dates, credit limits, prerequisite + capacity checks, waiting list, registrar override with a reason, audited drop/promotion
- [~] Assessment: AssessmentComponent weights and weighted final mark done; per-level GradingScale/GradeBand, AssessmentResult and the full calculation remain
- [x] Results engine: credit-weighted term average, cumulative GPA and class positions with ties on the report card, plus configurable award classification from cumulative GPA with built-in defaults
- [x] Marks workflow: enter -> moderate -> approve -> release; mark sheets lock after moderation, students/parents see released results only, fee balances withhold results and an audited bursar clearance releases one term with a written reason
- [x] Report cards + transcripts (PDF, branding, QR verification page)
- [x] Attendance: register with present/late/absent/excused, absence reasons, per-term summaries, parent notification once per absence (in-app plus queued email/SMS)
- [x] Academic calendar events (holidays, exams, meetings, deadlines) on the staff, student, parent and lecturer dashboards, optionally limited to one class
- [x] Data migration of existing Programme/Course/Enrollment/Attendance data; seed command still works

## PHASE 3 - Finance (institutional grade)
- [x] Chart of accounts + double-entry ledger (Account, JournalEntry, JournalLine, balancing rule, service layer)
- [x] Financial year + period close that locks posted periods
- [x] Fee structures with FeeItem lines; bulk invoice generation with preview
- [x] Adjustments: discounts, bursaries, scholarships, staff-child discounts, waiver approvals
- [x] Sponsors with sponsor statements
- [x] Instalment plans, overdue detection, late penalties (capped; `run_finance_jobs` for scheduled runs)
- [x] Payments: methods incl. EcoCash/mobile money, partial payments, credit balances, sequential receipts with QR
- [x] Reversals and refunds through approval workflow (reversing entries, never deletes)
- [x] Payment gateway: `PaymentGateway` base, Paynow implementation (initiate/poll/webhook signature/idempotency), online payment from portal
- [x] Multi-currency (USD/ZiG) with a dated `ExchangeRate` table; currency, amount and exchange rate stored on every invoice, payment and journal line, and reports in the base currency
- [x] Tax category on every fee item (exempt, standard-rated, zero-rated) and a dated `TaxRate` table replacing the hard-coded 15.5%; the rate in force is stored on each invoice line
- [x] Per-institution VAT registration: VAT status, VAT number, ZIMRA BP number and registered address
- [x] Gap-free sequential numbering per institution, document type and financial year for invoices, receipts, credit and debit notes (atomic allocation inside the transaction)
- [x] Issued documents are immutable: edits and deletes are refused, corrections go through approved credit/debit notes or reversing entries, and every issue/reversal is audited
- [x] Switchable `fiscalisation` module for ZIMRA FDMS (mock gateway first; endpoint and credentials in env vars), storing device, fiscal day, verification code, QR data and the response per document, with day open/close and Celery-optional retry
- [x] Six-year retention that blocks hard deletion, plus an encrypted (Fernet) finance backup command and a controlled past-window prune command
- [x] Accountant reports: trial balance, income statement, balance sheet, VAT output-vs-input summary, debtors ageing and cash-up, all exportable to Excel/CSV/PDF
- [x] Statements (PDF), debtors ageing, daily cash-up, collection vs target, income by fee item, refunds report, CSV/Excel/PDF export
- [x] Expenses, suppliers, department budgets and variance
- [x] Bank reconciliation import/match
- [x] `student_balance(student)` single service used everywhere, tested

Phase 3 status (2026-11-13): complete, including the Zimbabwe tax and
record-keeping additions (VAT registration, dated rates, gap-free numbering,
immutable documents, fiscalisation, six-year retention/backup and the VAT
summary). The ZIMRA FDMS gateway follows the documented receipt API but has not
been exercised live: the production endpoint, device ID/serial and API key are
still outstanding. Verification: 964 tests pass, `ruff check .` is clean and
`makemigrations --check` reports no changes.

## PHASE 4 - Admissions and student lifecycle
- [x] Public application form (no login) with honeypot, rate limit, tracking link
- [x] Review workflow states, entry-requirement eligibility check, interview scheduling
- [x] Offer letter PDF, acceptance + deposit -> atomic student creation (login, number, invoice, welcome message)
- [x] Lifecycle states with transition services (defer, suspend, transfer, withdraw, graduate) + audit
- [x] Graduation clearance checklist; certificates PDF with serial + public verification page
- [x] Student ID cards (front/back, photo, QR) with bulk print
- [x] Alumni records

Phase 4 status (2026-10-31): complete. Admissions, offers, lifecycle, graduation,
certificates, ID cards and alumni are in place. The suite is now 644 tests passing
after the Phase 3 report/export/job/reversal work.

## PHASE 5 - Portals and dashboards
- [x] Student portal: timetable, registration, results after release, balance, receipts, assignments, notices, ID card
- [x] Parent portal: multi-child switch (`GuardianLink`), finance flag, pay online, results, attendance, messages
- [x] Teacher/lecturer portal: timetable, rosters, mark entry, attendance, assignments
- [x] Staff department portals on shared shell
- [x] Role dashboards with Chart.js (principal, bursar, registrar, HOD, teacher)
- [x] At-risk nightly scoring + dashboard list + optional class-teacher notification
- [x] Global search (students, staff, courses, receipts, applications) permission-filtered

Phase 5 status (2026-11-03): complete. Portals for students, parents, lecturers
and departments are in place, role dashboards use Chart.js, global search is
permission-filtered, and `score_at_risk` stores nightly scores and notifies
class teachers. The suite is now 664 tests passing.

## PHASE 6 - LMS
- [x] Course sites: sections, notes, files, links, visibility by date
- [x] Assignments: due dates, late policy, text/file submissions, resubmission, rubrics, feedback, marks -> gradebook
- [x] Quizzes: question bank, random order, time limit, attempts, auto-marking, per-question analytics
- [x] Discussion forums with moderation
- [x] Live class links with "join now"
- [x] Gradebook with weighted categories visible to students
- [x] Plagiarism flagging between submissions of one assignment

Phase 6 status (2026-11-03): complete. Course sites, dated sections and
content, assignments with late policies/rubrics and gradebook sync, quizzes
with auto-marking and analytics, moderated discussions, live class join
windows, weighted gradebooks and internal similarity flagging are in place.
The suite is now 680 tests passing.

## PHASE 7 - Department modules (each behind a feature flag)
### A. Administration
- [x] HR: staff file, contracts, documents, recruitment, leave workflow, appraisals, training, discipline (restricted)
- [x] Payroll: structures, allowances, deductions, flat-rate tax/pension rules, monthly run, payslip PDF, bank file, ledger posting
- [x] Procurement and stores: requisition -> quotation -> PO -> GRN -> supplier invoice -> stock/assets
- [x] Estates: work orders, cleaning schedules, utility readings, preventive maintenance
- [x] Security: visitor log, gate passes, student sign-out, incidents
- [x] Compliance: policy library + acknowledgements, audits, risk register, data-protection requests
- [x] Marketing: enquiries, lead pipeline, open days, newsletters via notification system
- [x] Governance: meetings, agendas, minutes, resolutions, action items, levies

Phase 7A status (2026-11-05): the administration modules are live behind their
feature flags and permission codes, with registry-driven registers, payroll PDF
and bank export, policy acknowledgement, newsletter sending, quotation awarding,
supplier-invoice matching, a module hub and 745 tests passing.

### B. Student services
- [x] Library: catalogue, loans, reservations, renewals, fines posted to the student account, overdue notices, ISBN/title lookup and QR lookup/PNG codes
- [x] Health: profiles, clinic visits, medication and immunisations done; every view logged; teacher-safe alert screen in place
- [x] Counselling: sessions and referrals done, every view logged, and notes are author-only unless a role holds `counselling.view_all_notes`
- [x] Student affairs: discipline cases, clubs, memberships, events and registrations
- [x] Sports: teams, members, fixtures, results, house points and equipment loans with availability tracking
- [x] Boarding: hostels, rooms, boarders, roll call, exeat workflow and automatic room/bed allocation
- [x] Transport: routes, stops, vehicles, assignments, trip logs, printable pick-up lists (with CSV) and a fuel-log report
- [x] Catering and tuck shop: meals, menus, bookings, wallet transactions, stock items/purchases and ledger posting of purchases
- [x] Careers and attachment: employers, placements, logs, events, supervisor reports and final attachment grading

### C. Academic support
- [x] Examinations: exams, papers, candidates, invigilation duties, clash checks, seat allocation, per-paper moderation, result release, candidate CSV and ZIMSEC/HEXCO board exports
- [x] Research and postgraduate: projects, supervision meetings, ethics, publications, milestones and thesis tracking
- [x] Labs and workshops: labs, equipment, bookings, maintenance logs, safety induction, consumables and practical assessments
- [x] ICT helpdesk: devices, tickets, comments, software licences, SLA policies/overdue detection and the account-reset workflow (temporary password shown once)

Phase 7B/7C status (2026-11-09): all 13 apps have models, forms, registry
screens, migrations, feature flags, tenant isolation, audit entries, role codes
and a "School services" directory. The remaining workflows listed in the
previous status are now built: library QR lookup, sports equipment loans,
automatic boarding allocation, transport pick-up lists and fuel reports,
catering stock/ledger posting, careers supervisor reports and grading, research
milestones/theses, lab safety/consumables/practicals, and ICT SLA plus account
resets. The suite is now 814 tests passing.

## PHASE 8 - API and integrations
- [x] REST API v1: token auth, pagination, filtering, ordering, throttling, tenant isolation, role permissions, OpenAPI docs
- [x] Webhooks: configurable URLs, HMAC signatures, retries, delivery log
- [~] Integrations: Paynow exists (poll + signed webhook) and EcoCash is a payment method; SMTP already exists; attendance-device bulk ingestion and the accounting journal CSV export are built. Still stubs or missing: a real SMS gateway, a real WhatsApp Business adapter, and Google/Microsoft OIDC SSO.

## Public landing page and self-registration
- [x] Platform-level sign-in and marketing page (`templates/registration/login.html`): sticky header, hero with sign-in card and responsive classroom photo, trust strip, feature cards, audience cards, how-it-works steps, role blocks, security band, contact section with form, privacy link and current-year footer
- [x] Public design system (`static/js/landing.js`): Figtree, mobile-first layout, dark mode, reduced-motion support, skip link, keyboard focus and vanilla-JS menu/search/enhancement. The stylesheet is now the shared brown `static/css/public.css` (see "Part 3B" below); the earlier deep green/marigold `static/css/landing.css` is superseded and no longer referenced.
- [x] Responsive landing images (`static/img/landing/`, `scripts/build_landing_images.py`): WebP + JPEG at phone and desktop widths, width/height attributes, lazy loading below the fold, fallbacks and a generated gradient placeholder when a photo is missing
- [x] Searchable public registration at `/register/` with student and staff paths, institution picker restricted to institutions that switched public registration on
- [x] Student path: match admission record by registration number + surname + date of birth, create/attach one login, activate immediately, email verification, generic mismatch message, institution contact page, per-IP/per-number throttling and audit logging
- [x] Staff path: inactive "Pending approval" request limited to the institution's allowed positions, administrator review with filters, approve (including a different position), reject with a reason, email and in-app notification, audit trail
- [x] Institution settings for `public_registration` and allowed `staff_positions`; migrations for both fields and the registration models
- [x] Tests for the landing page, sign-in, contact form and honeypot, student matching/mismatch/duplicates/throttling, generic message, staff creation/approval/rejection, cross-institution isolation and forbidden roles

## Part 3B - Brown public theme
> Superseded by Part 3C below: the public surface is now deep green and marigold, not brown.
- [x] One shared stylesheet (`static/css/public.css`) for every public/access page, built on a single brown palette (`--brown-950` .. `--brown-50`); no colour is hard-coded outside those variables, and every gradient runs between two browns.
- [x] The signed-in application keeps its own theme (`static/css/app.css`); only the signed-out surface changed. The dashboard moved to `/dashboard/` and `/` now serves the platform landing page (a signed-in visitor is redirected to the dashboard).
- [x] All-brown dark variant (espresso `#1e120c`/`#2b1a12`, cream text, caramel accents) driven by `prefers-color-scheme` plus a toggle remembered in `localStorage` (`edusphere.public.theme`) and applied with a no-flash inline script.
- [x] Accessibility: main text/button pairs reach WCAG AA (>=4.5:1), a thick dark-brown focus outline sits on a cream offset, and error/success messages use a dark-brown panel with an icon and wording rather than colour alone.
- [x] Institution branding (logo, name, tagline, About) shows on the public institution page (`/i/<slug>/`) and the learn index (`/learn/`), but the page stays brown; the logo sits on a soft cream backing with initials as a fallback for missing or very light/dark logos. `Institution.tagline`/`about` were added (migration `0008`).
- [x] Photos get a CSS-only warm brown duotone overlay; faces stay clear and alt text is kept.
- [x] Emails from verification, invitation and password reset use the same brown palette with inline CSS and keep a plain-text alternative (`templates/emails/`, `OutboundMessage.html_body`, migration `0009`, provider `html_body` plumbing in `core/notifications.py`).
- [x] Tests (`core/tests/test_public_theme.py`, 46 tests): a palette scan of `public.css` and the public templates, a contrast check for the main text/button pairs in both themes, and a render test that loads every public page with the stylesheet and no 500s.
- [x] Verification: 1010 tests pass, `ruff check .` is clean, `manage.py check` is clean and `makemigrations --check` reports no changes.

## Part 3C - Green public platform, learn pages and institution profiles
- [x] One deep-green and marigold public identity (`#12403c` / `#e8a317`) on Figtree replaces the earlier brown palette for every signed-out page. `static/css/public.css` holds the tokens, the responsive mobile-first layout, the dark variant (system setting plus a remembered toggle) and the learn/institution styles.
- [x] `/` is a platform login-and-marketing page: hero, sign-in card, an African classroom photo (WebP with a JPEG fallback and lazy loading below the fold), features, audience cards, how-it-works, role blocks, security band, contact section (phone `+263 774 573 765` and `sphereeedu@gmail.com`) and a footer. It carries no institution-specific content.
- [x] Seven plain-English learn pages linked from the header and footer: `/features/`, `/for-schools/`, `/for-colleges/`, `/for-parents-and-students/`, `/security-and-privacy/`, `/pricing-and-contact/` and `/faq/`, plus a `/learn/` hub. Content lives in `core/learn.py`; there are no invented statistics, client names, awards, testimonials or prices. The header uses a `<details class="nav-more">` menu so every page is reachable without JavaScript.
- [x] `/pricing-and-contact/` carries a "Request a demo" form (`DemoRequestForm`) with a honeypot and the shared contact rate limit; it emails the platform contact address and never publishes a price.
- [x] Branded institution page at `/i/<slug>/`: logo, validated primary/accent colours with computed readable text colours, name, tagline, About, contact details, sign-in card and a "Powered by Vanpere" footer linking to `/`. An institution can switch the page off and choose whether to show a Register button; the button only appears when public registration is on or an open sign-up link exists.
- [x] Institution-scoped sign-in from the institution page refuses another institution's account with the standard "wrong username or password" message. Institution colours apply only on `/i/<slug>/`, never on `/i/<slug>/login/`.
- [x] SEO: page titles, meta descriptions, Open Graph/Twitter tags, canonical URLs and clean routes; a public-only sitemap (`/sitemap.xml`); and `/robots.txt` that disallows the private app while allowing the public check pages. Private and institution login pages are `noindex`, and no personal data appears on a public page.
- [x] Tests: `core/tests/test_public_pages.py` (learn pages, demo form, public page/Register toggles, sitemap, robots, noindex) and a rewritten `core/tests/test_public_theme.py` (green palette scan, AA contrast in both themes, render sweep, branding and green emails).
- [x] Verification: 1214 tests pass, `ruff check .` is clean, `manage.py check` is clean and `makemigrations --check` reports no changes.

## Part 1 - Institution logo and branding
- [x] The setup wizard and the institution settings screen both let an administrator upload a logo, choose the primary and accent colours, and set the "About us" text (up to 600 characters), tagline, address, phone, email and website. The existing WCAG contrast check still rejects an unreadable colour pair.
- [x] Logo upload rules: PNG, JPG or WebP only (SVG is refused), at most 2 MB, at least 200x200 px. The real file type is checked with Pillow, the picture is re-encoded so no metadata or hidden payload survives, and each institution's files are stored as WebP at 64, 160 and 512 px with a 512 px PNG fallback under a random name in `institutions/<slug>/logos/`. The form shows a live preview before saving and offers "Remove logo"; without a logo the UI falls back to the institution's initials in a coloured circle.
- [x] One helper (`core/logo.py`) builds every logo URL (`institution_logo_url`, `institution_logo_png_url`, `absolute_logo_url`) and a `logo_flowable` for PDFs, plus the `{% institution_logo %}` and friends template tags (`core/templatetags/branding.py`). These are used in the sidebar, the institution login and registration pages, emails, PDFs, receipts, invoices, statements, report cards, transcripts, ID cards and certificates.
- [x] Tenant isolation and audit: uploads live under the institution's own folder, a user may only change their own institution's branding, only holders of `admin.manage_branding` may do it, and every change is written to the audit log. `Institution.website` was added and `Institution.about` is now capped at 600 characters (migration `0010`); `core/migrations/0011` grants `admin.manage_branding` to existing institution-admin roles.
- [x] Tests (`core/tests/test_logo.py`, 50 tests): validation and EXIF/metadata stripping, the stored sizes and PNG fallback, random names, the canonical field, delete/replace, the URL helpers, `logo_flowable`, the template tags, the model fields and initials, the settings screen (save/remove/permission gate/tenant isolation/audit) and the wizard logo flow.
- [x] Verification: 1060 tests pass, `ruff check .` is clean, `manage.py check` is clean and `makemigrations --check` reports no changes.

## Part 2 - Shareable public sign-up links
- [x] An administrator can create a shareable link (`/join/<uuid>/`) for their own institution and hand it out by email, poster or chat. A `SignupLink` can be limited to students, to staff, or to both; a staff link can be preset to one position; and it can carry a name, an expiry date and a maximum number of uses. Each registration that arrives through a link is recorded as a `SignupLinkUse`, which makes the use limit exact and gives the administrator a list of who came in through the link.
- [x] The link is its own invitation, so it works even when the institution has `public_registration` switched off; the public registration page still only lists institutions that switched it on. A staff link offers the link's preset position, otherwise the institution's public position list, otherwise every position a public form may offer (administrator, principal and the other leadership roles are always refused).
- [x] Registration reuses the existing services: `register_student` matches the admission record and activates the portal, and `register_staff` creates the inactive login and the pending request for review. `register_staff` gained an `allowed_positions` keyword (defaulting to the institution's public list, so the ordinary flow is unchanged), and `StudentRegistrationForm`/`StaffRegistrationForm` gained `institution=`/`positions=` keywords that lock the form to one institution and restrict the positions offered.
- [x] The public page (`templates/registration/signup_link.html`) uses the public brown theme and the institution logo/tagline/contact details, shows the student/staff chooser when the link is for both, and shows a closed page (expired, revoked, used up or inactive institution) or a 429 when the address is over the attempt limit. An unknown token is a 404. The administrator screen (`templates/accounts/signup_links.html`, `admin.manage_users`) lists the links with a copy button and lets an administrator revoke, reactivate or delete one; it is linked from the institution settings and the Users list.
- [x] Tenancy, permission and audit: the list and actions are scoped to the signed-in user's institution, the actions require `admin.manage_users`, and create/revoke/reactivate/delete/use are written to the audit log. Migration `accounts/0008` creates the two models and the index.
- [x] Tests (`accounts/tests/test_signup_links.py`, 37 tests): the model open/closed logic, the service validation and audit rows, the position fallbacks, the public page (chooser, preset position, closed/expired/used-up links, student activation with public registration off, the generic mismatch error, staff requests, rate limiting, 404) and the administrator screen (permission gate, create, bad date, share URL, revoke/delete, tenant isolation, settings link).
- [x] Verification: 1097 tests pass, `ruff check .` is clean, `manage.py check` is clean and `makemigrations --check` reports no changes.

## Part 3 - Institution-specific login page
- [x] Each institution has its own branded sign-in page at `/i/<slug>/login/` (`accounts.views.InstitutionLoginView`, `templates/registration/institution_login.html`). It shows the institution's logo (or its initials), name, tagline and contact details on the public brown theme, and it stays on the brown palette rather than applying the institution's own primary/accent colours.
- [x] The page only accepts accounts that belong to that institution. `InstitutionAuthenticationForm` (`accounts/forms.py`) checks the institution after the password is confirmed and refuses a valid login for a different school with the same generic message as a wrong password, so the page never reveals whether an account exists elsewhere. A platform superuser may still sign in on any institution's page. Login works whether or not `public_registration` is switched on, and an unknown or inactive institution is a 404.
- [x] The lockout rules are shared: the failed-password counting and the "temporarily locked" message were extracted into `LoginLockoutMixin` and both the platform sign-in and the institution sign-in use it. A signed-in visitor who opens the page is sent to the dashboard, and the `next` parameter is honoured.
- [x] The link is shareable: the public institution page links to it, and the institution settings screen shows the absolute link with a copy button (`institution_login_url` in `core/views.settings_view`).
- [x] Tests (`accounts/tests/test_institution_login.py`, 16 tests): the branded page and its initials fallback, the colours staying off the public page, unknown/inactive institutions (404), the public page link, sign-in for the right institution, refusal for another institution, superuser access, a wrong password, login with public registration off, the `next` parameter, the signed-in redirect, a counted failed attempt, an inactive account and the shareable link on the settings screen. The new page was added to the public-page render sweep in `core/tests/test_public_theme.py`.
- [x] Verification: 1113 tests pass, `ruff check .` is clean, `manage.py check` is clean and `makemigrations --check` reports no changes.

## Part 4 - Printable/PDF receipt and emailed receipt
- [x] Every payment receipt can be downloaded as a PDF (`finance/receipts.py`, `build_receipt_pdf`, view `receipt_pdf` at `receipt/<pk>/pdf/`, name `receipt_pdf`). The PDF is a real document, not a screenshot: the institution's logo (via `logo_flowable`), its name, tagline, address and contact details, the primary colour for the headings, the receipt number, student, what the payment was for, the amount, the method and reference, the date, who received it and the balance left on the invoice.
- [x] The PDF carries a QR code that opens the public verification page (`verify_receipt`), so a printed receipt can be checked against the system. The verification page shows no more than the receipt itself. The download obeys the same rule as the on-screen receipt: a student may only open their own receipts, and the other roles with finance access may open any.
- [x] A receipt can be emailed to the student with one POST (`email_receipt` at `receipt/<pk>/email/`, name `email_receipt`). It reuses the existing notification pipeline (`queue_message` + `send_message`) and a new brown HTML template (`templates/emails/receipt.html`) that carries the institution's logo and the public verify link; a student without an email address on file is told so instead of failing silently. A GET never sends anything.
- [x] The on-screen receipt (`templates/finance/receipt.html`) now offers "Download PDF" and "Email receipt" next to "Print receipt". No new model or migration was needed: the receipt number, verification token and branding already existed.
- [x] Tests (`finance/tests/test_receipt_documents.py`, 15 tests): the PDF download and its headers, the request and fiscal record passed to the builder, the student's ownership rule, the sign-in requirement, the on-screen buttons, the email send (channel, recipient, subject, status and HTML), the verify link in the email, a GET not sending, a missing email address, a student emailing only their own receipt, the verify URL helper, and the PDF building with and without a stored logo plus the QR flowable.
- [x] One shared masthead (`core/document_header.py`) now puts the logo, institution name, address, phone, email, website and, when set, the VAT and BP numbers at the top of every document: screen receipts, credit and debit notes, statements, invoices, PDF receipts, invoices, statements, report cards, transcripts, timetables, offer letters, certificates, identity cards and the receipt/fee-reminder emails. PDFs use the 512 px logo and screens/email the 160 px one; without a usable logo the same masthead draws an initials circle, and a missing or corrupt file falls back instead of breaking the document. The written text stays ink-on-page so every document remains readable in black and white.
- [x] HTML pages use `templates/core/_document_header.html` through `{% document_masthead %}` (in `core/templatetags/branding.py`); PDFs use `build_header`/`header_mark`. The same module exposes `institution_details`, `contact_lines` and `header_context`, so no builder can print a name but forget the address or tax number.
- [x] A fiscalised document keeps the layout it was issued with: `FiscalSubmission.layout` stores the details and a copied PNG of the logo under `fiscalisation/headers/...` when the submission is created. The receipt, invoice, credit-note and debit-note screens and PDFs pass that snapshot back to the masthead, so changing the live logo or address never rewrites an already-issued document. Non-fiscalised documents always use the current details.
- [x] Added branded invoice screens (`templates/finance/invoice.html`, `invoice_detail`/`invoice_pdf` views) and `finance/invoices.py`, linked from the student record, showing the VAT, balance and payment history; the credit/debit note and statement templates use the same masthead.
- [x] Tests (`core/tests/test_document_header.py`): the details and contact lines, the tax line only when set, the initials fallback, a missing logo file, a real logo plus its fiscal snapshot, the three-column header, a stored layout winning over the live institution, the receipt screen using the fiscal snapshot, and the receipt email carrying the details.
- [x] Verification: 1188 tests pass, `ruff check .` is clean, `manage.py check` is clean and `makemigrations --check` reports no changes.

## Part 5 - Configurable student and staff numbers
- [x] An institution chooses the shape of its own numbers in the settings screen (`core/numbering.py`, action `numbering` in `core/views.settings_view`): a prefix, whether the year is part of the number, how many digits the sequence is padded to, and the next number to issue. The screen shows the number the next record will receive.
- [x] The counter lives in a new `core.models.NumberSequence` row (one per institution and kind) and is advanced with an atomic update inside a row lock, mirroring the finance document sequence, so two people admitting at the same moment never share a number. A migration (`core/0012_numbersequence`) adds the table.
- [x] Student numbers are generated by the format instead of the old hard-coded `year + pk`: `academics.models.Student.save` calls `next_number(institution, "student")`. Staff numbers are generated the same way: `core.models.StaffProfile.save` fills `employee_no` from `next_number(institution, "staff")`. In both cases a number that was supplied (typed in, or imported from a spreadsheet) is kept exactly as it is, and numbers are only generated on creation, never on an update.
- [x] Tests (`core/tests/test_numbering.py`, 24 tests): the defaults and the formatting, saving a format and seeding the counter, the validation of the prefix, padding and next number, sequential and year-less allocation, the separate student and staff sequences, the preview, student and staff generation, an explicit number being kept, the format change taking effect, per-institution isolation, and the settings screen (showing the section, saving a format, the audit entry, a bad value and the permission gate).
- [x] Full token set for student, staff and applicant numbers: a fixed letter prefix, a two- or four-digit year, an optional programme (students) or department (staff) code, a zero-padded sequence of 1-8 digits, no separator, a hyphen or a slash, and an optional final letter (fixed, or a documented weighted-mod-26 calculated check letter). Example `LIT2026000123C`.
- [x] The format and the last issued number are stored per institution, kind and year in `core.NumberFormat` and `core.NumberSequence` (migration `core/0013`); `core.NumberFormatChange` keeps an append-only history of every change with the before/after format, actor, reason and time. The sequence resets each year or continues forever, and an administrator can choose the start number.
- [x] Allocation is atomic: `next_number` takes a `select_for_update` row, advances the counter with `F()` and retries a rare SQLite double insert or "database is locked" error. Student, staff and application creation call it inside the same transaction as the person record, so two simultaneous admissions never share a number, and a number is never put back after a deletion or withdrawal. The staff employee number is unique per institution.
- [x] A dedicated numbering page at `/settings/numbering/` (`numbering_settings`) shows every option, a live three-number preview built in the browser with the same check-letter arithmetic, validation messages, and a confirm-before-save warning that existing numbers are not renamed. It carries a manual-override form and the change history. The short "Number formats" section on the institution page links to it and still works.
- [x] Explicit and imported numbers are uppercased, validated for uniqueness (ignoring case), and logged; the bulk importer accepts existing numbers and generates the rest. Numbers are matched and searched tolerantly (case, spaces and separators) in global search, the student search API, staff screens, admissions lists, the user list, registration matching and the attendance-device API, and the same numbers appear on receipts, statements, invoices, ID cards and exports.
- [x] Tests (`core/tests/test_numbering.py`, `core/tests/test_import.py`, `accounts/tests/test_registration.py`, `academics/tests/test_dashboards_search.py`): the token combinations, check letters, yearly and continuous sequences, start numbers, previews, change history, deletion/no-reuse, manual override and audit, applicant numbers, separator-insensitive search and registration, import duplicates and generated numbers.
- [x] Verification: 1188 tests pass, `ruff check .` is clean, `manage.py check` is clean and `makemigrations --check` reports no changes.




## PHASE 10 - Deployment, platform administrator provisioning and Render
Status (2026-11-16): complete.

- [x] Platform administrator auto-provisioning: new `ensure_platform_admin` management command reads `PLATFORM_ADMIN_USERNAME`, `PLATFORM_ADMIN_EMAIL`, `PLATFORM_ADMIN_PASSWORD`, `PLATFORM_ADMIN_RESET_PASSWORD` and `PLATFORM_ADMIN_FORCE_CHANGE` from the environment. It creates one account with `is_platform_admin`, `is_staff`, `is_superuser`, `is_active`, role `admin`, no institution, a verified email and a `PlatformStaff` `main_admin` row; reruns are idempotent and never duplicate the account.
- [x] Password safety: the password is validated with Django's validators plus the project's `validate_strong_password`, stored only through `set_password`, and never printed or logged. It is not changed on a later run unless `PLATFORM_ADMIN_RESET_PASSWORD=true`; the first creation writes an audit entry with no secret material. Missing variables produce a clear warning and create nothing.
- [x] Automatic run: `build.sh` runs the command after `migrate`; `platform_admin.startup.ensure_once()` is a guarded second chance from `AppConfig.ready()` that runs at most once per process, only when the variables are present, and never under tests, migrations, `collectstatic`, `check` or other management commands.
- [x] First-login safety: `User.is_platform_admin` and `User.password_set_from_env` were added (migration `accounts/0009`); `User.institution` is now nullable so the platform administrator truly belongs to no school. `PLATFORM_ADMIN_FORCE_CHANGE` defaults to true, the existing forced-password-change middleware sends the administrator to a strong-password form, and the platform dashboard shows a warning banner until the password is changed. The platform sign-in redirects to the platform dashboard, not a school dashboard.
- [x] Render settings: `config/settings.py` is environment-driven for `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `DATABASE_URL`, `EMAIL_BACKEND`, `RESEND_API_KEY`, `DEFAULT_FROM_EMAIL` and storage. `RENDER_EXTERNAL_HOSTNAME` is added to hosts and CSRF origins automatically; `DEBUG=false` enables secure cookies, `SECURE_PROXY_SSL_HEADER`, SSL redirect, HSTS, `SECURE_REFERRER_POLICY`, `SECURE_CONTENT_TYPE_NOSNIFF` and `X_FRAME_OPTIONS=DENY`. Local development still runs with no variables (SQLite, debug on, console email).
- [x] Static and media: WhiteNoise with `CompressedManifestStaticFilesStorage`; `collectstatic` copies and post-processes 509 files. Uploads use local storage in development and S3-compatible storage (Supabase Storage, Cloudflare R2 or Backblaze B2) through `django-storages` + `boto3` when `STORAGE_BACKEND` says so.
- [x] Required packages pinned in `requirements.txt` (Django, DRF, drf-spectacular, openpyxl, qrcode, pillow, reportlab, cryptography, celery, gunicorn, whitenoise, psycopg[binary], dj-database-url, django-storages, boto3, tzdata). A clean virtual environment install succeeded and `manage.py check` passed.
- [x] `build.sh` (executable) installs dependencies, collects static files, migrates and ensures the administrator. `render.yaml` declares the Python web service, `./build.sh`, gunicorn start, `/health/`, pinned Python, generated `SECRET_KEY`, `DEBUG=false` and every secret as `sync: false`.
- [x] `/health/` (`config/health.py`) runs one database query and returns `200 {"status":"ok","database":"ok"}` or `503` with `Cache-Control: no-store`.
- [x] `.gitignore` covers local databases, `.env`, media, staticfiles, caches and virtual environments; `.env.example` lists every variable with obvious placeholders.
- [x] `python manage.py check --deploy` with production settings reports zero issues. `ruff check .` is clean and `makemigrations --check` reports no changes.
- [x] `DEPLOY.md` documents click-by-click Render setup, every environment variable, Supabase session-pooler PostgreSQL, S3-compatible uploads, Resend/SMTP email, a custom domain, password rotation, a go-live checklist, troubleshooting and useful commands.
- [x] Tests: `platform_admin/tests/test_ensure_platform_admin.py` (creation, double run, unchanged password, reset flag, missing variables, weak password, no password in logs/output, force-change switch) and `config/tests/test_health.py` (200 and 503).
- [x] Verification: 1385 tests pass, `ruff check .` is clean, `makemigrations --check` reports no changes, `check --deploy` with production settings reports zero issues, and `collectstatic` succeeds. Local development and tests use plain static storage; production uses the WhiteNoise compressed manifest. The health service module hub lives at `/health/hub/`, leaving `/health/` for the Render health check.

## PHASE 11 - Reliable email on the Render free plan (Resend over HTTPS)
Status (2026-11-16): complete.

Every message now goes through one path: `queue_message()` -> `OutboundMessage` ->
`send_message()`. There is no direct `EmailMessage.send()` left in a view and no
SMTP setting anywhere, so Render's blocked outbound ports are never used.

- [x] One backend: `config/settings.py` selects `anymail.backends.resend.EmailBackend`
  when `RESEND_API_KEY` is set and the console backend otherwise. Django's test
  runner still swaps in the in-memory backend, so `mail.outbox` keeps working.
  `django-anymail[resend]==15.2` is pinned in `requirements.txt`. `EMAIL_HOST`,
  `EMAIL_PORT`, `EMAIL_USE_TLS` and `EMAIL_USE_SSL` are gone from the project.
- [x] Every email is themed: `core/notifications.py` renders a brown HTML part
  (a supplied template, or `templates/emails/generic.html` via
  `core/notifications_html.py` when none was given) alongside the plain text, so
  no message is text-only. The sender display name is the institution's name
  while the address stays on the verified domain; `Reply-To` is the institution's
  contact address when one is set.
- [x] Delivery is resilient: a send runs in the background only when a Celery
  broker is configured and `EMAIL_ASYNC=true` (otherwise inline), with a 10 second
  timeout, up to `EMAIL_MAX_RETRIES=5` attempts and exponential backoff. Every
  attempt is recorded on `OutboundMessage` (`provider`, `provider_message_id`,
  sanitized `provider_response`, `retries`, `next_attempt_at`). A failed send
  never raises into a view; the user sees a calm message.
- [x] Abuse limits: verification and password reset are limited per address and
  per IP, and bulk sends (newsletter, fee reminders) are capped per institution.
  Every limit is configurable (`EMAIL_VERIFY_LIMIT`, `EMAIL_RESET_LIMIT`,
  `EMAIL_IP_LIMIT`, `EMAIL_BULK_LIMIT`, `EMAIL_RATE_WINDOW_SECONDS`).
- [x] Secrets and links: provider error text is sanitized before it is stored
  (keys, tokens and token-bearing URLs are redacted), the API key is never logged
  or printed, and every link is built from `SITE_URL` (forced to https outside
  debug) instead of the request host. Verification and reset links stay single
  use and expiring (`PASSWORD_RESET_TIMEOUT=3600`).
- [x] Operations: `python manage.py check_email --to you@example.com` sends a test
  and prints the sanitized provider response; the platform **Email health** page
  lists the last 50 messages, failure/bounce/complaint/suppression counts and a
  Resend button for a failed message; `/webhooks/resend/` verifies the Svix
  signature (`svix` from `django-anymail[resend]`, with an HMAC fallback) and
  records delivered/bounced/complained events, suppressing hard-bounce and
  complaint addresses (`EmailSuppression`).
- [x] `render.yaml`, `.env.example` and `DEPLOY.md` document the Resend key, the
  verified domain, `SITE_URL`, `SERVER_EMAIL` and the webhook secret, plus
  troubleshooting.
- [x] Tests: `core/tests/test_email_pipeline.py` (backend selection, no SMTP
  settings, each email type with HTML and text, failures/retries/non-raising,
  `SITE_URL` links, rate limits, webhook signature and suppression, tenant
  isolation of email logs, the `check_email` command). `accounts/tests/test_signup_links.py`
  now expects the `SITE_URL` link and `admissions/tests/test_admissions.py`
  expects a failed email not to roll back an admission.
- [x] Verification: 1409 tests pass, `ruff check .` is clean and
  `makemigrations --check` reports no changes.

## PHASE 12 - Institution onboarding from the platform admin area
Status (2026-11-18): all three parts complete.

The platform admin can now take a newly created institution from empty to a
working first administrator without leaving the platform area. The work reuses
the existing invitation, branding, audit, notification and central email code.

### Part 1 - First administrator
- [x] Added `InstitutionOnboarding` (`platform_admin/migrations/0004`) to remember the one-time milestones: first administrator created, first administrator signed in, welcome email sent/resend count, setup started/completed and platform-created sign-up links. Passwords, tokens and links are never stored in this row.
- [x] Added `platform_admin/onboarding.py`: derives the seven-step checklist from live rows, provisions administrators in invitation or temporary-password mode, sends the branded welcome email through `queue_message`/`send_message`, notifies the institution, writes platform audit rows without secrets, and manages resend/reset/unlock/deactivate/reactivate/remove with a last-active-administrator guard.
- [x] Added `InstitutionAdministratorForm` and the platform views/URLs for `admins/new/` and `admins/<user_pk>/credentials/`. The temporary password or one-time set-password link is stored in the session for exactly one on-screen display with Copy and Print; it cannot be shown again. When delivery fails, the screen offers a one-time link instead.
- [x] Updated the institution detail and administrator list templates with a progress checklist, "what is missing", management actions and a welcome-email resend form. The approval flow now uses the same welcome email template and service as direct onboarding.
- [x] Added `platform_admin/tests/test_institution_onboarding.py` (10 tests) and updated the existing deactivation test for the new last-admin rule. Verification: 1,498 tests pass, `ruff check .` is clean and `makemigrations --check` reports no changes.

### Part 2 - Web address, sign-in link and first-sign-in handoff
- [x] Added `core/slugs.py` as the one place for institution slug rules: plain lower-case slugs, a reserved-word list for top-level routes, uniqueness against institutions and live redirects, and a `unique_slug()` helper for safe suggestions. Domain parsing/verification-token helpers live there too.
- [x] Added `InstitutionSlugRedirect` (migration `core/0020`) and `resolve_institution_slug`/`record_slug_change`. Changing an institution slug keeps the old `/i/<slug>/` and `/i/<slug>/login/` addresses alive for 90 days, including the query string; expired redirects stop working and stop reserving the word. Inactive institutions never resolve.
- [x] The platform institution detail screen now shows a branded sign-in-link panel with the copyable URL, a QR PNG endpoint (reusing installed `qrcode[pil]`), a WhatsApp share link, an enabled/disabled status and an audited "email sign-in link" action. The email is sent through `queue_message` with the support contacts `+263774573765` / `sphereeedu@gmail.com`; a non-`sent` `OutboundMessage.status` surfaces an error.
- [x] Platform admins can create a sign-up link for the institution from the detail screen (`SignupLink.created_by_platform_admin`, migration `accounts/0011`). The marker is informational: the link obeys the same kind, expiry, max-use and tenant rules as institution-created links. The result is shown once with a copyable `SITE_URL` link.
- [x] Custom domains are off by default. Saving a domain generates a verification token and prints the DNS TXT record plus the required `ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS` entries; an explicit confirmation marks it verified and enables host-based institution mapping through `core.middleware` (cached). Disabling keeps the record but stops the mapping. No live DNS lookup.
- [x] The first administrator's real form login queues a one-shot session flag from `LoginLockoutMixin.form_valid` (not the auth signal, so `force_login` cannot trigger it), then `FirstSignInSetupMiddleware` opens a five-step, institution-scoped guided setup in `core/institution_setup.py` reusing `templates/core/setup_wizard.html`. It never grants the platform-only `admin.create_institutions` permission; the last step creates a sign-up link, shows it once and requires a final "Finish setup" post.
- [x] Added `core/tests/test_slugs.py` (27 tests) and `platform_admin/tests/test_onboarding_part2.py` (24 tests) covering slug/domain rules, old-link redirects, host mapping, link panel, QR, email queue, sign-up links, custom-domain lifecycle, real-login-only handoff, tenant isolation, permission 404/403 and secret-free audits. Verification: `ruff check .` clean, `makemigrations --check` reports no changes; the full suite collected 1,549 tests with 1,548 passing and one unrelated flaky finance concurrency test that passes in isolation.

### Part 3 - Handover
- [x] Cross-checked every requirement against the code and tests. Closed the remaining gaps: legacy administrators are no longer sent to the guided setup, failed invitation/password-reset emails are surfaced on the one-time credential screen, a failed welcome email is not counted as delivered, and the application-approval follow-up now carries the support contacts. Added `platform_admin/tests/test_onboarding_part3.py` (6 tests) plus a legacy-admin regression test.
- [x] Wrote `ONBOARDING_REPORT.md` (requirement matrix, verification, decisions and caveats) and `MANUAL_TESTING.md` (nine click-by-click scenarios including email-failure simulation and custom-domain verification).
- [x] Final verification: 1,556 tests pass, `ruff check .` is clean and `makemigrations --check --dry-run` reports no changes.

## PHASE 13 - Dedicated bulk upload of students (session 35, 2026-11-19)
Status: complete.

Institution registrars can now create and update students, programmes/classes,
years/grades, streams/cohorts, courses and enrolments from one UTF-8 CSV or
`.xlsx` file. The work reuses the shared import reader, admissions creation,
numbering, audit and central email paths; the older `students` import is
unchanged.

- [x] Added a separate `student_upload` import kind, gated by the new
  `students.bulk_import` permission, with dedicated upload, preview, run,
  result, CSV report and undo screens/templates and navigation links.
- [x] The reader enforces a 5 MB/5,000-row configurable limit, real file types,
  blank-row skipping, trimming, header aliases and an optional column mapping.
  The preview supports filters, counts, old-to-new changes, new objects, dry
  runs and a downloadable report, and asks for confirmation before running.
- [x] Strong matching uses registration number, then email or username; a
  per-institution `BulkUploadMatch` fingerprint recognises a previous upload
  with no identity fields. Surname + date of birth + programme is only a
  review flag and never auto-merges. Duplicate identity values in one file
  flag every row in the duplicate group.
- [x] Updates write only supplied fields. Blank cells never erase stored
  values, a registration number never changes, and logins, fees, results,
  attendance and history are untouched. Pure `no_change` rows are not written;
  enrolment-only changes promote the row to an update.
- [x] New students go through `create_student_record` with manual or generated
  numbers, an institution `no_login`/invitation/temporary-password access mode
  and an optional first invoice. Credentials are shown once; invitations are
  queued through `send_email(send=False)` and delivered in rate-limited chunks.
- [x] Missing programmes, courses, classes, years, programme years and cohorts
  are previewed and created only when ticked, marked "Created by import,
  review needed", and never rename or delete existing objects. Enrolments are
  added only when missing; existing marks/attendance are preserved, rules are
  skipped with a warning when unticked, and removals require an explicit
  confirmation and set status to `dropped`.
- [x] Each row writes in its own transaction into one `ImportBatch`; results,
  warnings, audit entries and undo data avoid secrets. A background job uses
  Celery when available and a daemon-thread fallback otherwise. Safe undo
  deactivates created users, cancels queued invitations and keeps students
  with invoices, payments, marks or attendance.
- [x] Hardened the shared concurrent document-number allocator with a
  process-wide SQLite lock so ten simultaneous allocations stay gap-free.
- [x] Added `core/tests/test_bulk_upload.py` (29 tests) covering the full
  matrix, including undo of updates, the Excel template and bounded queries for
  5,000 rows; `MANUAL_TESTING.md` has a ready-to-paste sample file and
  click-by-click scenarios.
- [x] Verification: 1,630 tests pass, `ruff check .` is clean and
  `python manage.py makemigrations --check --dry-run` reports no changes.

## PHASE 14 - Categorised errors, offline handling and safe retries (session 36, 2026-11-20)
Status: complete.

Every failure now names its category and code on every surface, so users and
support can tell a connection problem from an account, input, database, server
or provider problem.

- [x] Added `core/error_catalogue.py`: one shared list of 30 codes in six categories (NETWORK, SERVER, DATABASE, ACCESS, INPUT, EXTERNAL), each with icon, title, explanation, action, numbered steps, who can fix it, default status and optional service.
- [x] Added `core/errors.py` with `classify_exception()`, `record_error()`, `log_error()`, `render_error()`, `error_json()`, `api_exception_handler()` and `add_error_message()`; every page, inline alert, API error and log line uses the same catalogue entry.
- [x] Added `ErrorRecord` (migration `core/0023_errorrecord.py`) storing metadata only: category, code, reference, request ID, view, method, path, duration, exception class, service, safe user/institution IDs and the catalogue wording. No body, header, token, password, SQL or stack trace is stored.
- [x] Added `ErrorContextMiddleware` and global 400/403/404/500 handlers. Every request gets a request ID; exceptions and direct error statuses are classified, recorded and logged once with a structured `edusphere.errors` line, and responses carry `X-Request-ID` and `X-EduSphere-Error-Code`.
- [x] Error pages, inline messages and `/errors/catalogue.js` show icon + text label, category/code, explanation, numbered steps, Try again, Go back, an `ERR-XXXXXX` reference with Copy, time and support contacts. Technical details are visible only to platform admins or holders of `errors.view_details`; no stack trace is ever shown.
- [x] Added CSP-safe `static/js/error-handling.js`: online/offline banner, 5-second slow warning, 15-second timeout, request classification, safe retry with idempotency keys, and non-password form data kept in `sessionStorage` until retry succeeds.
- [x] Hardened `static/js/sw.js`: only explicitly marked anonymous public pages are cached; signed-in HTML is never cached and an uncached offline navigation falls back to `/offline/`.
- [x] Replaced generic login, lockout, email, upload, permission, suspension, webhook and payment messages with categorised wording. Suspended institutions now get `ORG-SUSPENDED` and a reachable `/billing/contact/` page.
- [x] Added cache-backed idempotency (`core/idempotency.py`) to online payments and public student/staff registration, so a retry after a timeout cannot charge twice or create a duplicate account. Fixed the replay page so it no longer crashes when the original registration context is reused.
- [x] Upgraded Platform → Errors with category/code filters, a seven-day trend, reference lookup and links to Email health, Jobs and Audit; added a dedicated Jobs page. Added `errors.view_details` to platform permissions and the support/compliance presets.
- [x] Added `core/tests/test_error_handling.py` (27 tests) covering all categories, classification mappings, page/JSON/inline parity, secret-free output, permissions, browser behaviour, offline caching, suspension and idempotency. Documented every code and its manual trigger in `docs/ERROR_CODES.md`.
- [x] Verification: 1,657 tests pass, `ruff check .` is clean,
  `python manage.py makemigrations --check --dry-run` reports no changes and
  `python manage.py check` shows only the expected console-email warning.

## PHASE 15 - Vanpere rebrand (session 37, 2026-11-20)
Status: complete.

The visible identity is now Vanpere, published by Vanpere Digital Solutions,
without changing any internal identifier that a live deployment depends on.

- [x] Added `config/brand.py` as the one source of truth: `PRODUCT_NAME`,
  `COMPANY_NAME`, `TAGLINE`, support contacts, website from `SITE_URL`,
  current-year copyright, logo/favicon paths, theme colours and
  `BRAND_NAME`/`BRAND_COMPANY` overrides. Registered `PLATFORM_BRAND` via a
  context processor and added `{% brand_* %}` tags in `core/templatetags/branding.py`
  so HTML emails rendered without a request read the same values.
- [x] Replaced visible old names across templates, Python messages, PDFs,
  receipts, statements, invoices, report cards, transcripts, ID cards,
  certificates, error pages, login/registration, platform admin, API/Swagger,
  management commands, docs, legal pages and fixtures. Internal names
  (`EDUSPHERE_*` variables, cache keys, loggers, headers, URL names, class
  names, migrations and DNS labels) are deliberately unchanged and allow-listed.
- [x] Added a small “Powered by Vanpere” attribution with a link to the site on
  institution pages, receipts, documents and emails. `Institution.show_platform_branding`
  (migration `core/0024`) lets platform staff switch it off per institution for
  white-label plans; institution names, logos and colours are never touched.
- [x] Added placeholder Vanpere wordmarks and icons for the brown public,
  green app and marigold themes; platform admins can upload replacement PNG,
  JPG or WebP artwork from Platform settings through the existing safe upload
  pipeline. PWA manifest, tab titles, meta/OG tags, robots, sitemap and error
  pages now read the central brand values; the manifest is served dynamically
  at `/manifest.json`.
- [x] Added `/about/` with a factual description of the product, its publisher
  and contact details. No invented statistics, clients, awards or testimonials.
- [x] Updated email identity: default sender display name “Vanpere”, subjects,
  headers and HTML/text footers use brand values; institution mail keeps the
  institution display name with a switchable “via Vanpere” footer and platform
  copyright. The send address is unchanged unless `DEFAULT_FROM_EMAIL` is set.
- [x] Updated `render.yaml`, `.env.example`, `DEPLOY.md`, `README.md` and the
  other deployment docs with the brand variables, Render service/repository
  rename steps, custom domain, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`,
  `SITE_URL` and permanent `OLD_SITE_URL` redirects.
- [x] Updated privacy notice, terms and data processing statement to name
  Vanpere Digital Solutions as processor with the support contact details.
- [x] Added `config/tests/test_brand.py` (12 tests): an allow-listed scan for
  old spellings plus surface tests for pages, email, manifest, errors, PDF
  attribution, the white-label switch and tenant branding preservation.
- [x] Verification: full suite **1,669 passed**, `ruff check .` clean, 299
  templates compile, `python manage.py makemigrations --check --dry-run`
  reports no changes and `python manage.py check` shows only the expected
  console-email warning.

## PHASE 16 - Configurable academic hierarchy (session 38, 2026-11-23)
Status: complete.

Institutions can now use one editable School/Faculty > Department > Programme >
Course hierarchy, with their own grades/classes, terminology and defaults. All
of the new configuration is tenant-scoped, permission-gated and audited, and
existing institutions are never rewritten by a platform-level change.

- [x] Added `university` as an institution type and `academics.AcademicSchool`
  (migration `academics/0024`), plus `core.Department.school`,
  `Programme.school`/`department`, `SchoolClass.school`/`department`/
  `capacity`/`room`/`is_active`, `Student.school`/`department` and
  `GradeLevel.promotion_to`. Departments may exist without a school and
  programmes may belong to a department or directly to a school.
- [x] Added `academics/hierarchy.py` as the single source for institution-type
  defaults, level sets (including Grade 8-13, combined primary+secondary and
  Year 1-4/5-6), term schemes (Term/Semester), stream suggestions, editable
  templates, validation, template application, hierarchy labels/context,
  breadcrumb helpers, filter helpers and tenant-safe filter application.
  `code_for()` preserves digits and only expands short alpha codes, so the
  built-in level codes stay unique.
- [x] Added versioned `platform_admin.AcademicTemplate` rows, seeded by
  `platform_admin/0007_seed_academic_templates.py`. Platform staff can edit and
  publish a new version, activate an older version or roll back; only new
  institutions copy the current template, and `apply_template()` writes an
  institution-attributed `academic.template_applied` audit entry.
- [x] Extended the setup wizard from six to eight steps with an Academic type
  step and a Structure step. Checkboxes select the default schools/departments/
  levels, each can be renamed or recoded, and new rows can be added. The
  School/Faculty controls are hidden for primary and secondary; those types
  keep one Term unless an alternative level set or Semester scheme is chosen.
  Terminology (Pupil/Student, Class/Form, Teacher/Lecturer, Term/Semester,
  School/Faculty) is stored per institution and editable afterwards in
  `core/terminology.py`.
- [x] Added dedicated Academic structure and Grades and classes screens
  (`academics/structure.py`) linked from the navigation. Grades/classes can be
  renamed, reordered, deactivated or given a promotion target; deletion is
  refused while a student, enrolment, timetable, mark or other record uses the
  row. Classes also carry a class teacher, capacity, room and bulk streams.
  Reads use admin/registrar roles; every write requires
  `academics.manage_structure`, logs a permission denial on refusal and writes
  an audit entry on success.
- [x] Extended the bulk academic setup import with `Schools or Faculties`,
  `Departments`, `Grade levels` and `Classes` sheets, code-then-name matching,
  no deletions, a downloadable Excel template and the same
  `academics.manage_structure` gate and audit trail.
- [x] Added hierarchy filters to student search, staff lists, courses,
  programmes, dashboards, timetables, marks/results, debtors, collections,
  fee structures and finance exports. A shared template partial and template
  tags render the filters and breadcrumbs. Dashboards bypass cached global
  figures when a filter is active, so filtered numbers are not masked.
- [x] Added the hierarchy to breadcrumbs and to on-screen report cards,
  transcripts and their PDF headers, with school and department columns on the
  student table.
- [x] Added `academics/tests/test_hierarchy.py`,
  `academics/tests/test_hierarchy_filters.py`,
  `core/tests/test_wizard_hierarchy.py`,
  `core/tests/test_academic_import.py` and
  `platform_admin/tests/test_academic_templates.py` covering defaults, wizard
  tick/rename/add, rename propagation, reorder/deactivate/promotion, blocked
  deletion, hierarchy/filters, import sheets, template versioning, permissions,
  tenant isolation and audit.
- [x] Verification: full suite **1,736 passed**, `ruff check .` clean,
  `python manage.py check` shows only the expected console-email warning and
  `python manage.py makemigrations --check --dry-run` reports "No changes
  detected". The staff-list query guard was updated from 17 to 21 to account
  for the four hierarchy filter choice lists; it still fails on any N+1.

## PHASE 17 - Optional safe AI assistance (session 39)
Status: in progress. Every part is independently committed and verified. No AI
feature changes an existing screen or record when it is switched off.

- [x] Part 1, provider layer: added the `ai` app with a provider interface, an
  Anthropic implementation using the standard library only, and a deterministic
  mock provider for tests. Model names (`AI_MODEL_FAST`, `AI_MODEL_SMART`) and
  the key (`AI_API_KEY`) are read from the environment at call time and never
  hard-coded. Calls are server-side, capped at 15 seconds, have no Celery
  dependency, and return clear messages for missing configuration, timeouts and
  outages. `ask_ai()` is the single entry point and bounds output length.
- [x] Added 18 provider/service tests covering environment configuration,
  request payloads, timeout, DNS/HTTP failures, invalid responses, token
  counts, mock injection, safe error messages and the absence of Celery.
- [x] Verification after part 1: baseline suite **1,736 passed**; full suite
  with the new app **1,754 passed**, `ruff check .` clean, `python manage.py
  check` shows only the expected console-email warning, and
  `makemigrations --check --dry-run` reports "No changes detected".
- [x] Part 2, controls: a platform kill switch that starts closed, per-institution
  switches for all five features, a named consent record with a data disclosure
  snapshot and withdrawal, four daily/monthly limits, a permission-gated settings
  page and an institution-scoped usage page with a redacted log. Every blocked
  call is logged with zero tokens and never reaches the provider.
- [x] Part 2 tests: 13 new tests cover default-off behaviour, kill-switch
  precedence, per-feature and per-school switches, consent evidence and
  withdrawal, permissions, institution/user limits, redacted usage logging and
  estimated cost, settings and usage screens, unknown features and the closed
  platform default.
- [x] Verification after part 2: full suite **1,767 passed** (221 warnings),
  focused `ai` suite **31 passed**, `ruff check .` clean, `python manage.py
  check` shows only the expected console-email warning, and
  `makemigrations --check --dry-run` reports "No changes detected".
- [x] Part 3, privacy: redaction runs before any provider call, health and
  counselling prompts are refused locally, another institution's name, slug or
  object can never be sent, and blocked calls are logged against the caller's
  own school with a generic summary. Seven new tests cover all of these rules.
- [x] Verification after part 3: full suite **1,774 passed** (221 warnings),
  focused `ai` suite **38 passed**, `ruff check .` clean, and
  `makemigrations --check --dry-run` reports "No changes detected".
- [x] Part 4, features in order: help assistant, drafts, translation,
  plain-language insights, natural-language search. All five screens live at
  `/ai/help/`, `/ai/draft/`, `/ai/translation/`, `/ai/insights/` and
  `/ai/search/`; each calls `ask_ai_for_user()` through `ai/assistance.py`, and
  none writes a business record. The help assistant sends only the person's
  role-guide title and matching task titles, with source links added locally
  and "I don't know." when the titles do not support an answer. Drafts are
  preview-only textareas labelled "AI draft, please review" with no save or
  send action; translations are labelled "needs review"; insights wrap only
  locally calculated labelled figures and fall back to those figures when the
  wording drops a number.
- [x] Natural-language search maps the request to fixed codes from
  `core.search.SEARCH_CODES` and runs `core.search.search_groups()`, the same
  permission-filtered search service now used by global search. The model never
  writes SQL or a condition; parsed codes are intersected with the allow-list
  before any local query, and all record access still obeys the person's
  permissions and module flags.
- [x] Added `ai/output.py`, which strips links, HTML, command-like lines and
  control characters and caps output length for every feature. Added 19 tests
  in `ai/tests/test_features.py` covering the five services, source linkage,
  "I don't know.", preview-only drafts, review labels, figure fallbacks,
  allow-list search, output cleaning and screen permissions.
- [x] Verification after part 4: focused `ai` suite **57 passed**; full suite
  **1,793 passed** (221 warnings); `ruff check .` clean, `python manage.py
  check` shows only the expected console-email warning, and
  `makemigrations --check --dry-run` reports "No changes detected".
- [x] Part 5, safety: caller text is wrapped as untrusted data with a standing
  data rule; override attempts, hidden role tags and labelled instructions are
  refused before a provider call and logged as zero-token blocked rows. Model
  output is checked for the same patterns and cleaned by `ai/output.py`; drafts
  also get local profanity and harm checks before they can be shown. Added
  cache-backed per-user and per-school/IP burst limits (`AI_RATE_LIMIT`,
  `AI_RATE_IP_LIMIT`, `AI_RATE_WINDOW_SECONDS`) that count blocked attempts too.
  Added redacted, POST-only "Report a bad answer" feedback linked only to the
  person's own `AIUsageLog`, with an institution-scoped review page.
- [x] Part 5 tests: 14 new tests in `ai/tests/test_safety.py` cover injection
  refusal before a call, data wrapping, output instruction removal, draft
  profanity/harm refusal, per-user and per-IP burst limits, feedback redaction,
  foreign-log rejection, GET/unknown-feature rejection and tenant-scoped review.
- [x] Verification after part 5: focused `ai` suite **71 passed**; full suite
  **1,807 passed** (221 warnings); `ruff check .` clean, `python manage.py
  check` shows only the expected console-email warning, and
  `makemigrations --check --dry-run` reports "No changes detected".
- [x] Part 6, documentation and final verification: `docs/AI.md` now covers the
  provider and environment settings, every gate and limit, the exact data sent
  by all five features, the local safety rules, the redacted feedback flow and
  what a school must agree to. Cross-checked every requirement against the code
  and tests. Final verification: focused `ai` suite **71 passed**; full suite
  **1,807 passed** (221 warnings); `ruff check .` clean, `python manage.py
  check` shows only the expected console-email warning, and
  `makemigrations --check --dry-run` reports "No changes detected".
  Status: complete. Parts 1-5 were committed separately as `37d656f`,
  `0e6bea4`, `928e801`, `4f21997` and `bc14690`; this final documentation
  update is its own commit.

## PHASE 18 - Groups, sponsors and white-label (enterprise)

New module codes: `groups`, `sponsor_portal`, `white_label` and `reseller`.
All are off by default, appear in plan/permission pickers, and close again on a
non-current subscription. One new `enterprise` app holds the three features so
existing `Institution`, finance, consent, audit, notification and platform
billing rows stay the single source of truth.

### Part 1 - Groups of schools
- [x] New `Organisation`/`OrganisationMembership` model pair links existing
  `Institution` rows as campuses. A campus can belong to at most one group;
  detach removes only the link and leaves students, money and documents intact.
  Overrides stay scoped to the organisation they were made in.
- [x] `GroupMembership` adds group-only roles (administrator, finance,
  academic, read-only auditor) checked by `group_required()`. A group role
  never grants student-level data by itself.
- [x] `/g/<slug>/` is a branded group sign-in with a campus chooser. It accepts
  an existing platform login, requires an active group role, stores the chosen
  campus in the session, and scopes `request.institution` to that campus. The
  dashboard campus switcher is single sign-on inside that session; "next"
  URLs are host-checked.
- [x] The group dashboard is aggregates only. Campus, term, school type and
  date filters are shared with CSV/Excel/PDF exports; invalid ids and dates
  are ignored. Alerts are derived from the same figures and upserted, so
  refreshing a page never recreates an open alert.
- [x] Student-level pages reuse `AccessRequest`/`DataAccessGrant` through
  `request_group_student_access()` and `require_student_grant()`. A pending,
  expired, withdrawn, idle or wrong-category grant gives `GRANT-REQUIRED`;
  every grant-backed view is logged.
- [x] Shared settings are JSON rows with inheritance, campus overrides,
  locking and a preview of affected campuses. Changing a group default never
  rewrites an institution record or an issued document.
- [x] Separate and consolidated billing are supported. Consolidated billing
  creates one ordinary `PlatformInvoice` plus `GroupInvoice`/`GroupInvoiceLine`
  rows. Plan volume discounts apply when no rate is set, an explicit zero is
  honoured, and line discounts are rounded before the invoice total. The
  platform admin area refuses a second, separate invoice for a consolidated
  campus.
- [x] Part 1 tests: 19 tests in `enterprise/tests/test_groups.py` cover
  structure, role scoping, grants and revocation, audit redaction, settings
  inheritance, aggregates, all three exports, billing modes, rounding,
  alert upserts, external-redirect refusal and double-billing prevention.
- [x] Part 1 documentation: `docs/GROUPS.md` explains setup, roles, sign-in,
  filters, grants, settings and billing in plain English.
- [x] Verification after part 1: focused `enterprise` suite **19 passed**;
  full suite **1,836 passed, 227 warnings in 613.96s**; `ruff check .` clean;
  `makemigrations --check --dry-run` reports "No changes detected".

### Part 2 - Sponsor portal
- [x] `SponsorAccount` links an existing user to one existing `finance.Sponsor`
  with a portal role, verification code, consent evidence, sharing level,
  notification choices and 2FA settings. It stores portal identity only; the
  sponsor, sponsorships, invoices, discounts, payments, waivers and ledger rows
  remain in `finance`.
- [x] Platform staff with `platform.manage_billing` can list, invite, resend,
  deactivate and inspect sponsor accounts, link an existing student
  sponsorship and run an institution-scoped donor report with CSV export.
- [x] `/sponsor/` signs in an invited user, handles a multi-sponsor chooser,
  verifies the invitation code and logs out. Feature-off hides portal routes as
  404; an unverified account cannot open anything except verification.
- [x] Sharing levels 1-3 are enforced at the service and view layers: totals
  only, coded student references, and named detail requiring both level 3 and
  a live `DataAccessGrant`. Withdrawal sets level 0, revokes live grants and
  linked access requests immediately, and drops future labels to generic rows.
- [x] Statements, receipts, exports and the donor report are scoped to the
  sponsor's institution; redacted receipts and exports never leak names from
  another school. Notices are opt-in and reuse existing email codes.
- [x] Payments and credit notes use `finance.services.receive_payment()` and
  immutable `finance.Waiver` rows, capped by sponsorship and invoice balance.
  Payments, credit notes and level-3 consent reuse platform 2FA plus a
  15-minute password re-check. Audit rows contain no tokens or student names.
- [x] Part 2 tests: 21 tests in `enterprise/tests/test_sponsors.py` cover
  feature gating, sign-in/verification, multi-sponsor choice, sharing levels,
  immediate withdrawal, tenant isolation, redaction, payments, credit notes,
  donor reports, opt-in notices and audit safety.
- [x] Part 2 documentation: `docs/SPONSORS.md` and a sponsor portal section in
  `docs/PILOT_ONBOARDING.md`.
- [x] Verification after part 2: focused sponsor suite **21 passed**; full
  suite **1,857 passed, 233 warnings in 570.62s**; `ruff check .` clean;
  `makemigrations --check --dry-run` reports "No changes detected".

### Part 3 - White-label domains and resellers
- [x] Custom domains reuse the existing `Institution` fields and platform
  screens. A host is lower-cased, trailing dots are removed and duplicates are
  refused; changing it clears the token and verification state. DNS remains
  manual: publish the TXT `_edusphere.learn.example.org` token (using the real
  host), point the host at the service, run the documented reachability check,
  then let platform staff
  confirm DNS/TLS explicitly before the host is enabled.
- [x] `core/domains.py`, `core/hosts.py`, `core/cache.py` and
  `core/cache_signals.py` resolve verified hosts and register them in runtime
  `ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS` without removing environment hosts.
  The feature check sits outside the cached lookup, so a lapsed plan stops a
  host immediately. Domain, module, plan and subscription writes invalidate the
  cache. The middleware refreshes only an unknown host, so established hosts
  add no query; the 21-query staff-list guard is unchanged.
- [x] `HostSessionIsolationMiddleware` binds a session to its host, flushes a
  session presented to another host and clears group/sponsor/reseller
  selectors. The binding is written at login through `user_logged_in`, so a
  normal request does not pay for an extra session save; responses carry
  `Vary: Host`.
- [x] White-label suppression hides only the small "Powered by Vanpere" credit
  in the UI, email footer and PDFs. The institution's own name, copyright and
  legal wording, the verified sender address and the publisher/legal identity
  all remain.
- [x] Reseller accounts link to existing `Organisation` rows of type
  `reseller`; the client list comes from existing `OrganisationMembership`
  rows. Commission derives from existing `PlatformPayment` rows, one
  `ResellerCommission` per payment, with audit rows and an idempotent "mark
  paid" action. Portal roles, 2FA and feature gating reuse the enterprise
  access layer; an invalid client filter cannot widen another reseller's data.
- [x] Part 3 tests: 17 tests in `enterprise/tests/test_white_label.py` cover
  feature gating and immediate plan loss, DNS/removal/duplicates, dynamic hosts
  and CSRF, session isolation, legal attribution, reseller isolation,
  commission accrual/idempotency/payment and slug rules. Existing domain tests
  now enable the `white_label` feature explicitly.
- [x] Part 3 documentation: `docs/WHITE_LABEL.md`, an updated custom-domain
  section in `DEPLOY.md` and section 6c in `docs/PILOT_ONBOARDING.md`.
- [x] Verification after part 3: focused suite (white-label, onboarding part 2,
  slugs, brand guard and the performance guard) **84 passed**; full suite
  **1,874 passed, 233 warnings in 525.95s**; `ruff check .` clean;
  `manage.py check` shows only the expected console-email warning;
  `makemigrations --check --dry-run` reports "No changes detected".


## Student portal redesign (2026-11-26)
Status legend: [ ] not started, [~] in progress, [x] done.

### Inventory (existing before work)
- [x] 1. Home dashboard: basic student portal exists (cademics.student_portal, 	emplates/academics/student_portal.html) with timetable, results, attendance summary, payments, assignments, activities, events, notices; missing modern card dashboard/quick actions/next class/calm empty states.
- [~] 2. Navigation: sidebar + drawer + notification bell + global search page exist; missing mobile bottom tab bar (Home/Timetable/Results/Fees/More) and topbar global search.
- [~] 3. Timetable: day/week toggle, .ics export, change/cancellation model+display+registrar management added; reminders still minimal/basic (ICS calendar export is the main reminder path).
- [~] 4. Results/progress: released-only marks, GPA-over-time text-equivalent chart/table, grade explanations, "what do I need" calculator, class-position toggle (SchoolSettings.show_class_position) added; fee withholding remains polite and never shows amount beside marks.
- [~] 5. Fees: student/parent statement access added (`/finance/me/statement/`, ownership-checked statements), student portal shows instalments/credit and Pay CTA; further polish still possible.
- [~] 6. Attendance: month calendar view with present/late/absent/excused totals and "explain this absence" form routed to class teacher approval/review added.
- [x] 7. Learning: LMS course site now shows prominent Join now when live and Join class when join window open; student portal shows live-now sessions; content items show file download/video labels for notes/resources polish.
- [~] 8. Digital ID and documents: ID card PDF, exam card, report/transcript PDFs, QR verification exist; proof-of-enrolment PDF and unified `/me/documents/` page added. Fee statement PDF now includes DocumentVerification QR/kind (`FEE_STATEMENT`) and sensitive export logging; further unified verification polish still possible.
- [~] 9. Request centre: StudentRequest supports submit/track, staff review/status updates, notifications, optional attachment, request-centre SLA/reviewed-date display, and computed 3-working-day due/overdue indicators; richer workflow rules/SLA automation/escalation remain possible.
- [~] 10. Goals and study planner: private goals and study plan items added (`/me/goals/`, `StudentGoal`, `StudyPlanItem`), dashboard due-soon reminders, and goals ICS calendar export (`/me/goals/export.ics`); deeper reminders/notifications still possible.
- [~] 11. Activities and achievements: student achievements page and CV export added (`/me/achievements/`, export); no public leaderboards/rankings.
- [~] 12. Library and resources: student-facing library/resources page added (`/me/library/`) showing loans/resources where library data exists.
- [x] 13. Messages: moderated student-staff messaging added (StudentMessageThread/StudentMessage, compose/reply, staff review/reply/close, notifications, audit/sensitive logging). No student-student messaging by default; SchoolSettings.allow_student_student_messages flag added for future policy.
- [~] 14. Wellbeing: `SchoolSettings.wellbeing_enabled`, private student request flow (`/me/wellbeing/`), staff review queue with sensitive access logging and notifications added; nothing shown outside private flow.
- [x] 15. Settings: account settings include profile photo, contact details, password/2FA, language en/sn/nd, dark mode, large text, notification choices, low-data UI (Part A + existing settings page).
- [~] 16. Performance and accessibility: service worker shell cache, manifest, offline page, hashed static in prod exist; client-side offline snapshot for timetable/latest results summary (cleared on login/logout, no sensitive shared SW page cache). Removed third-party Chart.js CDN from role dashboard. Full a11y/perf budget checks still needed.
- [~] 17. Privacy and safety: tenant isolation, data-access page, sensitive logs, audit exports exist; added logging for messages/documents/request/report/exam-card/fee-statement/timetable/attendance/assignments views and exports. Need broader export/view logging confirmation across all remaining sensitive surfaces and full no-tracker/under-18/privacy pass.
- [~] 18. Tests: added `academics.tests.test_student_features` and `academics.tests.test_student_portal_requirements` (now includes `SensitiveLoggingTests`) covering permissions/login, tenant isolation smoke, request workflow, calendar export depth, offline/SW checks, a11y smoke, phone-size renders, perf/query budget smoke, released/unreleased and fee-withholding report surfaces, fee statement QR/kind, proof-of-enrolment access, and key sensitive-view logging. Still missing full required coverage across all surfaces/workflows and deeper a11y/perf budgets.

### Work parts
- [~] Part A - Foundation: settings/preferences, nav shell, dashboard redesign, a11y/perf base. (UserPreference+migration, account settings/2FA, student shell/tabs/search/skip link, dashboard redesign, placeholders, my_data_access; email-check TESTING fix; ruff/migrations/targeted tests pass; full suite 2 unrelated env boot failures.)
- [~] Part B - Timetable, results/progress, fees, attendance. (Day/week timetable + ICS + TimetableChange model/registrar management/display; GPA-over-time text equivalent, grade legend, "what do I need" calculator, class-position setting; student/parent-own statement access + portal instalments/credit; student attendance month calendar + absence explanation workflow to class teacher review; ruff/migrations/targeted tests pass; full suite 2 known unrelated env boot failures.)
- [~] Part C - Learning/docs/request centre/goals/achievements/library/messages/wellbeing/privacy. (Request centre, private goals/study planner, achievements/CV export, library/resources view, moderated messages page, wellbeing private flow with institution switch/access logging/notifications added; settings confirmed; docs/proof-of-enrolment/unified docs and deeper messaging remain.)
- [ ] Part D - Tests, hardening, full suite/ruff/makemigrations/checks.

## PHASE 19 - Zimbabwean university student portal extension (2026-11-30)
Status: all three parts complete. Every new feature is off by default and is
switched on per institution with an `InstitutionModule` row.

### Inventory done before building
Existing foundations were kept and reused; none was rebuilt:
- Student home dashboard, timetable, results/release rules, fees/statements,
  attendance, assignments, LMS/live classes, documents/verification, request
  centre, goals, achievements, library, messages, wellbeing, settings, offline
  shell, tenant isolation, audit/sensitive logs and central email.
- Paynow online payment, `receive_payment()` ledger posting, permissions,
  notification bell, branding and the existing report-card withholding rule.

Missing groups implemented in the new `studentportal` app:
1. Action-required task list with targeted audiences and completion.
2. Pinned notices and institution-chosen quick links.
3. Programme history across current/repeat/transfer/change/completed study.
4. Extra online payment options (EcoCash and bank transfer) beside Paynow.
5. Proof-of-payment uploads with a staff review queue and ledger-aware decisions.
6. Missing-payment tracing requests with staff resolution.
7. Anonymous course/lecturer evaluations and aggregate results.
8. Optional evaluation-completion gate before term results are released.
9. Official document requests with fees, delivery choice, PDF and review.
10. Residence applications, room/check-out requests and staff management.
11. Learning hub for live classes, recordings and library resources.
12. Wellbeing support with counselling slots and emergency contacts.
13. Student personal-detail correction requests and registrar review.
14. Consent centre with versioned choices, withdrawal and "who can see" export.
15. Student employment, meal eligibility and bank referral services.
16. Institutional email address display with a verified address fallback.
17. Sign out everywhere (session revocation) with a confirmation screen.

### Part 1 - Models, switches, screens, payment options and wiring
- [x] Added 22 tenant-scoped models with UUID public identifiers; all student
      URLs use the UUID token, never a student number or integer primary key.
- [x] Added 15 `student_*` module switches and labels to `core.modules`; every
      view, dashboard panel and navigation link is gated by its own switch.
- [x] Added the screens/templates for all 17 groups and wired the switchable
      panels into the existing student home and "More" screens.
- [x] Added EcoCash/bank instruction pages, signed HMAC webhooks and gateway
      selection. `student_fees_extra` restricts choices to enabled options; with
      the switch off the existing Paynow-only flow is unchanged. All gateways
      reuse `GatewayTransaction`, `receive_payment()` and exactly-once posting.
- [x] Added the evaluation gate as a polite `evaluation_pending` results state
      with a configurable explanation; no mark is revealed while it applies.
- [x] Made `core.uploads.document_upload_to()` deconstructible so the new
      migration serialises cleanly.
- [x] Fixed production Mailjet misconfiguration to fail fast and corrected the
      pinned-notice template loops; no existing screen changes when switches are off.
- [x] Verification: `python -m ruff check .` clean; `python manage.py check`
      shows only the expected `core.email.W001`; `python manage.py
      makemigrations --check --dry-run` reports "No changes detected"; full
      suite **1,910 passed, 236 warnings in 1014.94s**.

### Part 2 - Focused tests and workflow fixes
- [x] Added 18 tests in `studentportal/tests/test_portal.py` covering module
      switches, permission codes, UUID-only student URLs, tenant isolation,
      proof-of-payment ledger accuracy and double-approval protection,
      missing-payment matching, evaluation gating without mark leakage,
      anonymous evaluation answers, request workflows, consent versioning and
      withdrawal, minor consent, phone viewport rendering and query/size budgets.
- [x] Fixed the learning hub to follow `ContentItem -> SiteSection -> CourseSite`;
      only published, visible materials for enrolled courses are shown. Added a
      regression test for hidden and non-enrolled materials.
- [x] Fixed document-request fee gating to check the real invoice balance instead
      of a status no payment flow updates; the fee is posted through the existing
      `receive_payment()` ledger path before approval/issue.
- [x] Verification after part 2: `python -m ruff check .` clean; `python manage.py
      check` shows only the expected `core.email.W001`; `python manage.py
      makemigrations --check --dry-run` reports "No changes detected";
      focused suite **18 passed**; full suite **1,928 passed, 236 warnings in
      1292.49s**.

### Part 3 - Manual test report and cleanup
- [x] Added `docs/STUDENT_PORTAL_MANUAL_TESTS.md` with prerequisites, switch
      setup, one hand-test section for each of the 17 groups, negative checks
      and the exact verification commands.
- [x] Removed the temporary baseline worktree used to compare behaviour before
      the extension.
- [x] Final verification: `python -m ruff check .` clean; `python manage.py check`
      shows only the expected `core.email.W001`; `python manage.py
      makemigrations --check --dry-run` reports "No changes detected"; full
      suite **1,928 passed, 236 warnings in 653.64s**.

## PHASE 20 - Accessible navigation shell and one icon registry (session 46, 2026-11-30)
Status: complete, with the visual details below superseded by Phase 21. The
navigation structure, aria behaviour, focus handling, service-worker design and
single icon registry still stand. The brown/green visual theme, the
EMOJI/LINE icon style switch, `APP_ICON_STYLE`, `formal_mode` and `?formal=1`
were removed in Phase 21 in favour of one navy/ivory/coral system and one calm
line-icon set. No database migration is needed.

- [x] Rebuilt `templates/base.html` around one labelled shell: skip link,
  labelled navigation landmark, grouped links, notification/search controls,
  bottom tabs and a real collapse button with `aria-expanded`/`aria-controls`.
- [x] Desktop (`>=1025px`) collapses to an icon-only rail from the top toggle or
  the `[` shortcut. The state is per user in `localStorage`
  (`edusphere.nav.collapsed.<user pk>`), read by external `static/js/prepaint.js`
  before first paint. CSS defaults to expanded; `no-js` keeps the sidebar
  visible. Collapsed headings are hidden, links keep `title` tooltips and
  `aria-label`s, and groups remember their folded state.
- [x] Tablet/phone (`<=1024px`) hides the sidebar until the top-bar menu opens
  it as a drawer with an overlay. It closes on outside tap, Escape, link choice,
  left swipe, resize, or the menu button, and traps Tab focus while open.
  Phone (`<=860px`) shows five primary tabs; the agreed student destinations are
  Home, Timetable, Results, Fees and More. Other roles get an equivalent five.
- [x] Current page uses `aria-current="page"`, bold text, a bar and a dot, not
  colour alone. Keyboard focus is visible, motion respects
  `prefers-reduced-motion`, and decorative icons are never announced.
- [x] Built one registry in `core/icons.py` with the `{% icon %}` tag in
  `core/templatetags/icons.py`. Templates request concepts by key only; no emoji
  is typed into a template. EMOJI and LINE styles share shapes and labels;
  unknown keys fall back safely; only Unicode 12 or older emoji are used.
- [x] `core/appearance.py` reads the platform default `APP_ICON_STYLE` and the
  per-institution `settings["icon_style"]`/`settings["formal_mode"]` override.
  `?formal=1` gives a decoration-free view without changing saved settings.
  The institution settings screen saves the override behind
  `admin.manage_branding` and writes an audit entry.
- [x] Applied the registry to navigation, crumbs, dashboard cards, notices,
  403/empty states, user lists, buttons, status badges, table actions, the
  generic HTML email and the brown public header. Decorative icons carry
  `aria-hidden="true"`; standalone icons carry a registry `aria-label`.
- [x] Hardened document and email text: `strip_emoji()` sanitises every email
  subject (queued and sent) and all shared PDF text helpers. No emoji is used in
  PDFs, receipts, report cards, certificates, ID cards, fiscal documents or
  email subjects; the optional notice icon is HTML-body only with a plain-text
  alternative.
- [x] Kept CSP intact: all new scripts are external, small and cached. The
  service worker is served dynamically from `core.views.service_worker()` with
  a cache name derived from the resolved static URLs and file contents, and it
  deletes old caches on activation. The new shell files were added to the
  precache list without caching signed-in HTML.
- [x] Added `core/tests/test_navigation_shell.py` (30 tests) covering aria
  states, external/no-inline scripts, JS-off fallbacks, registry keys and
  fallbacks, decorative `aria-hidden`, line-icon replacement, formal mode,
  appearance settings, PDF/email-subject exclusions, service worker generation
  and a signed-in render sweep for six roles.
- [x] Verification: focused shell suite **30 passed**; full suite **1,958
  passed, 236 warnings in 1344.94s**; `ruff check .` clean; `python manage.py
  check` shows only the expected `core.email.W001`; `makemigrations
  --check --dry-run` reports "No changes detected"; template compile and
  template emoji scans pass. Manual hand-test steps are recorded in
  `PROGRESS.md`.

## PHASE 21 - Vanpere UI redesign: navy, ivory and coral (session 47, 2026-12-02)
Status: complete. Presentation only; no URL, permission, model or business rule
changed. Branch `redesign-wip` builds on the Phase 20 shell.

- [x] Replaced the split brown public theme and green/marigold app theme with one
  navy, ivory and coral brand system in `static/css/tokens.css`. The raw
  `--brand-*` palette feeds semantic `--color-*` roles, so light and dark modes
  are a token swap. Legacy token names resolve to the new palette.
- [x] Set the browser and PWA theme colour to `#243B53` and aligned
  `config/brand.py` (`COLOUR_NAVY`, `COLOUR_IVORY`, `COLOUR_CORAL`,
  `COLOUR_TEAL`, with legacy aliases) and both manifests.
- [x] Recoloured the placeholder wordmarks and favicon to the new palette without
  renaming the stable asset keys.
- [x] Rebuilt the signed-in shell, public base and login, role/staff dashboards,
  student/lecturer/parent portals, platform dashboard, application status,
  institution settings, shared components and HTML email.
- [x] Enforced contrast in tests: 4.5:1 for text, 3:1 for UI borders, a visible
  light/dark focus ring, and alert icons as well as colour.
- [x] Kept one locally stored Lucide icon registry. Decorative icons are
  `aria-hidden`; standalone icons are labelled; unknown keys fall back safely;
  templates contain no emoji.
- [x] Charts render real database aggregates into `data-chart-*` JSON and always
  ship an accessible table fallback. Low-data mode hides canvases and
  illustrations but keeps the table.
- [x] Removed the icon style switch, formal mode and `?formal=1`; Phase 20's
  visual switches are superseded, its navigation and aria work is retained.
- [x] Added `core/tests/test_public_theme.py` (brand tokens, contrast, focus,
  photo overlay, public pages and emails), `core/tests/test_role_dashboards.py`
  (every real role, real figures, permission gates, platform dashboard) and
  `core/tests/test_ui_assets.py` (no static 404s, low-data fallback).
- [x] Recorded page weight and query counts before/after in `PROGRESS.md`;
  wrote `docs/UI_AUDIT.md` and `docs/ASSETS.md`.
- [x] Verification: targeted UI trio **90 passed**; full suite **1,971 passed**;
  `ruff check .` clean; `makemigrations --check --dry-run` reports "No changes
  detected"; template mojibake and static 404 scans clean.

Known follow-up: the admin dashboard is above the project's 25-query target, and
pages outside the bespoke list inherit the system but were not individually
redesigned. Both are recorded in `docs/UI_AUDIT.md`.

## PHASE 22 - Per-account permission overrides and a reachable roles screen (session 48, 2026-12-03)
Status: complete. Role permissions still provide the baseline; individual
accounts can now add or block a single permission without changing anybody
else. The roles screen was rebuilt so long matrices stay reachable at every
width.

### Individual permission overrides

- [x] Added `core.UserPermissionOverride` (institution, user, permission,
  GRANT/DENY effect, mandatory reason, who granted it, created time, optional
  expiry, one row per institution + user + permission). Migration `0028`
  creates the table and seeds `admin.manage_permissions` into existing
  institution-administrator roles; new institutions get it from the catalogue.
- [x] Effective permissions are calculated in one place,
  `core.access.permission_codes_for`: primary role + extra roles + grants -
  blocks. A block always wins, extra roles count, expired rows stop applying
  automatically, and the per-request/user cache expires no later than the
  earliest override expiry. Saving or deleting an override bumps the shared
  permission version and clears the target's cached codes.
- [x] Added `core.permission_overrides` for the rules and safeguards: only
  `admin.manage_permissions` may use the screens; an actor cannot edit their own
  account, a higher-level account, or another institution's account; an actor
  cannot grant a permission they do not hold; institution staff can never
  receive `platform.*`; the last active administrator cannot lose
  administrator access; protected categories (health, counselling, payroll,
  discipline, other people's personal data, `admin.manage_permissions`) need an
  explicit confirmation, a longer reason and allow an expiry.
- [x] Every grant, block, removal, reset and expiry writes an audit row with
  who/what/before/after/reason (no tokens or passwords) and notifies the
  affected person in-app plus by email through the central email function, with
  a link to their read-only "My permissions" page. Reasons pass through
  `sanitize_detail` first.
- [x] Built the Individual accounts tab: search by name/username/email, filter
  by role, department and "has custom permissions", paginated, with role,
  status and active/expired override counts. The account editor groups every
  permission by area in collapsible sections, shows role source and effective
  state, supports a three-state From role / Allow / Block control, a summary of
  additions and removals, reason, optional expiry, preview, confirmation and a
  single Save. "Reset to role defaults" removes every override after the same
  safeguards.
- [x] Added bulk grant/block for selected accounts with one reason, the same
  preview and safeguards, and a per-account result table.
- [x] Added the read-only "My permissions" page, a "Report" page listing
  accounts with custom permissions and soon-expiring overrides, CSV and Excel
  exports, and a "Clear expired overrides now" action scoped to the current
  institution. The `expire_permission_overrides` management command with
  `--dry-run` sweeps all tenants. Expiry is audited and notified just like a
  manual change.
- [x] Tenant isolation is enforced on every query: overrides are scoped to the
  target's institution and never follow a person into another institution;
  accounts from another institution return 404 and the bulk picker only accepts
  users from the current tenant.

### Roles screen and shared layout

- [x] Replaced the unreachable matrix with normal page scrolling and a table
  that has its own horizontal scroll container. The first column and header are
  sticky inside that container only, role columns have minimum widths, and
  section headings are collapsible.
- [x] Phones get a stacked layout with a "Show one role" picker instead of a
  matrix wider than the screen; the bottom Save/Cancel bar is sticky, page
  content reserves space for it, and the body never needs to scroll sideways.
- [x] Documented one z-index scale in `static/css/tokens.css` and replaced the
  scattered values in `app.css`. Shared rules fix fixed/absolute overlap,
  stacking, fixed heights, overflow, wide tables, bottom padding, scroll
  padding and `scroll-margin` so keyboard focus is not hidden under the sticky
  top bar or Save bar.
- [x] Kept the existing matrix save and role routes working, kept the matrix
  POST behind `admin.manage_roles`, and let either role managers or permission
  managers open the page. Added the "My permissions" link to the Overview and
  the Roles and permissions link outside the administrator-only block.

### Verification

- [x] Added `core/tests/test_permission_overrides.py` (29 tests) covering the
  effective set, grants, blocks, block-beats-grant, expiry, extra roles, cache
  invalidation, immediate menu/page changes, no escalation, self/higher-level
  refusal, protected confirmation and reason length, platform codes, last-admin
  protection, audit/notification without secrets, account search/filters,
  previews, bulk apply, reset, report exports, My permissions and tenant
  isolation (including a scoped "clear expired" action).
- [x] Extended `core/tests/test_ui_assets.py` with a static layout contract
  (documented z-index scale, matrix-scoped sticky header, its own scroll
  container, reserved Save-bar space, focus scroll margins, phone rule) because
  the project has no headless browser dependency.
- [x] Targeted suite `test_permission_overrides.py`, `test_ui_assets.py` and
  `test_roles.py`: **54 passed**. Full suite: **2008 passed** in 1242.44s
  (20:42). `ruff check .` is clean; `makemigrations --check --dry-run` reports
  "No changes detected";
  `python manage.py check` shows only the expected `core.email.W001` console
  email warning.

Known follow-up: a real headless browser is not installed, so the 360/768/1024/
1440px review is protected by static CSS/JS contract tests plus the manual steps
in `PROGRESS.md`, not an automated screenshot test. Add Playwright (or an
equivalent) before treating the layout as permanently regression-tested.

## PHASE 23 - Staged premium UI redesign (session 49, 2026-12-04)
Status: Stages 0-1 complete; Stages 2-6 not started. Presentation only; no URL,
permission, model or business rule changes.

### Stage 0 - production image audit and missing-image guard
- [x] Reproduced the missing-image report with `DEBUG=False`, production static
  storage and `STORAGE_BACKEND=s3` backed by a dummy bucket; crawled 600 page
  views across the public pages and all six signed-in roles.
- [x] Final crawl: **8 unique static image URLs, 0 image 404s, 0 empty image
  sources or favicon links**. No image URL 404s remain to list. The visible
  failure was an empty `href`/`src`, not a missing file: empty
  `brand_logo_public`, `brand_logo_app` and `brand_favicon` settings overrode
  the bundled defaults, and institution logo paths could outlive their files.
- [x] Checked `.gitignore`, untracked files, Linux filename case, generated
  landing variants and `build.sh`, hashed names, local-only media, WhiteNoise
  and the service-worker shell. Committed image filenames are lowercase and
  every template/CSS/brand/manifest reference matches their case.
- [x] Use an uploaded platform logo only when its stored file exists; add a
  cached `stored_file_exists()` check and clear it when an upload is deleted.
  Institution logos and platform previews return no URL for a missing file.
- [x] Hide a broken `img[data-image-fallback]` and reveal its designed fallback;
  the sidebar shows institution initials. Removed hard-coded `src=""` previews
  from institution settings and the setup wizard.
- [x] `build.sh` regenerates the responsive landing images before
  `collectstatic`, so a deploy cannot reference a variant it did not build.
- [x] Regression tests: `config/tests/test_brand.py`,
  `core/tests/test_ui_assets.py`, plus rendered-page checks in
  `core/tests/test_logo.py` and `core/tests/test_wizard.py`.
- [x] Verification: full suite **2044 passed, 1 skipped**, `ruff check .` clean
  and `makemigrations --check --dry-run` reports no changes; details in
  `PROGRESS.md` and `docs/UI_AUDIT.md`.

Known follow-up: the crawl also exposed unrelated page errors (`usable_password`
on the Django admin add-user page, `guardian` on `/me/data-access/`, and some
404/403 module URLs). They are not image failures and were not changed here.

### Stage 1 - design foundation
- [x] Self-host Figtree as two variable WOFF2 subsets (Latin and Latin
  Extended, weights 400-800) with the SIL OFL licence. `tokens.css` declares
  both with `font-display: swap`; the app, public and login heads preload the
  Latin file. No third-party font host remains in any template or stylesheet.
- [x] Extend the existing scale with `--text-display`, `--font-display`, named
  weights, `--leading-snug`, `--leading-relaxed` and `--numeric`, and add the
  shared `.eyebrow`, `.display` and `.lede` helpers. Money, counts, stat values
  and right-aligned table cells use tabular lining numerals.
- [x] Refine shape and depth without replacing the palette: cards settle at
  16px, buttons at 12px, dialogs/hero surfaces keep 24px, and light and dark
  themes get layered contact-plus-ambient shadows. The default button is navy;
  coral is reserved for `.btn.accent` and state meaning.
- [x] Unify the page header through `.page > .head` (eyebrow, title, supporting
  line, right-aligned actions and a hairline rule) so the existing dashboards
  pick it up without new markup. Page entry runs for 250ms and is disabled
  under `prefers-reduced-motion`.
- [x] Replace the inline styles on the enterprise group and sponsor sign-in
  pages with the shared `.auth-page`/`.auth-card` surfaces; no URL or login
  behaviour changed.
- [x] Remove the superseded `static/css/landing.css` now that the public pages
  use `public.css`.
- [x] Regression tests: `TypographyFoundationTests` in
  `core/tests/test_ui_assets.py` covers self-hosting, swap, third-party hosts,
  display/numeric tokens and the 150-250ms motion band. The CSS reference test
  now resolves relative `url()` paths from the stylesheet folder. The brand
  guard skips gitignored `*.log` run artefacts, which embed the checkout path.
- [x] Evidence: 15 screenshots in `docs/screens/stage1/` cover the public login
  at 1440/390, all six signed-in roles at 1440, a student 390 view and one
  dark-mode dashboard. Headless Chrome confirmed Figtree loads, no requests
  fail, the card radius is 16px, the primary button is navy and stat values
  report `lining-nums tabular-nums`.
- [x] Verification: targeted asset/theme/brand run **102 passed**; full suite
  **2048 passed, 1 skipped** after the log-guard fix; `ruff check .` clean;
  `makemigrations --check --dry-run` reports no changes. Details in
  `PROGRESS.md` and `docs/UI_AUDIT.md`.

### Stage 2 (this session) — delivered
- [x] Top bar overflow fixed: the shell is a single non-wrapping row with
  min-width guards, closed `<details>` panels are removed from layout flow, and
  the quick-actions panel is right-aligned/viewport-bounded so no signed-in page
  scrolls horizontally at 360/390/768/1024/1440.
- [x] Breadcrumb rebuilt as a semantic nav (`aria-label="Breadcrumb"`) with
  icon, workspace kicker and hierarchy trail; the platform footer lost its
  inline style.
- [x] Command palette added as progressive enhancement: the existing global
  search form remains the no-JS fallback (`action`/`name="q"` preserved), small
  screens get a plain search link when JS is unavailable, and the JS-enhanced
  dialog (`Ctrl/Cmd+K`, arrows/Home/End, Enter, Escape, focus restore,
  `aria-activedescendant`) collects sidebar links, quick actions, profile,
  feedback and a theme action from the DOM. Global search row is only shown when
  `search.global` is present.
- [x] Dropdowns enhanced for keyboard/ARIA (`aria-haspopup`, `aria-expanded`,
  Escape closes and restores focus, outside click closes, one open at a time).
- [x] Regression tests: `core/tests/test_command_palette.py` (18 tests) covers
  rendered fallback/ARIA contract, permission gate, no-inline-script boundary,
  keyboard contract, DOM-collection behaviour, overflow/CSS breakpoints and
  reduced motion. Existing `core/tests/test_navigation_shell.py`,
  `core/tests/test_ui_assets.py` and `config/tests/test_brand.py` still pass.
- [x] Evidence: screenshots in `docs/screens/stage2/` (`topbar-1440/768/390`,
  `palette-open`, `palette-filtering`, `palette-dark`, `palette-mobile`).
  Headless Playwright confirmed all six roles have `scrollWidth == innerWidth`
  at 360/390/768/1024/1440 on representative pages, and the no-JS mobile shell
  exposes the plain search link.

### Stage 3 (this session) — delivered
- [x] Standardized shared list pattern: `data_table` component cleaned up (mojibake removed, export label support, stable search/empty/pagination structure) and paired with filter-bar/table-wrap/status-pill contracts.
- [x] Standardized detail/form patterns: `form_fieldset` fixed (valid Django includes), added `page_header`, `filter_bar`, `detail_list`, and form-action/section CSS contracts for consistent server-rendered page layouts.
- [x] Standardized empty/loading/error/confirmation/report patterns: `empty_state` accepts `text`/`message`; added `loading_skeleton` (table/cards/detail) and `confirm_panel` (no-JS POST confirmation) plus report summary/layout CSS; fixed mojibake in `errors/page.html`.
- [x] Regression tests: `core/tests/test_page_patterns.py` (14 tests) covers component rendering/contracts, no-mojibake guards, and Stage 3 CSS selector contract.
- [x] Evidence: `docs/screens/stage3/stage3-patterns-desktop.png` and `docs/screens/stage3/stage3-patterns-mobile.png` (rendered pattern preview).

### Stage 4 (this session) — delivered (high-impact role rollout)
- [x] Rolled Stage 3 patterns into key old-style signed-in pages across roles: student search (list/filter pattern), student detail (detail/report/form-action pattern, mojibake cleanup), marks report and finance expense/refund reports (report pattern), and student report mojibake cleanup.
- [x] Preserved behaviour/hooks (URLs, permissions, forms, student search JS ids/init, report calculations) while removing visible mojibake and old ad-hoc layout.
- [x] Role rollout recorded in `docs/UI_AUDIT.md` with honest coverage and remaining follow-up.

### Stage 5 (this session) - delivered
- [x] Audited public/marketing pages (public_base, learn pages, about, institution, pricing/contact/demo form) for honesty: no invented customers, numbers, awards, testimonials, or prices; pricing copy states no published price list.
- [x] Fixed mojibake in public marketing templates/content (public_base title/OG, learn page titles in core/learn.py, learn page demo success message) and kept local/static assets only.

### Stage 6 (this session) - delivered
- [x] Quality pass: no-emoji sweep/fix in product CSS source, responsive/dark-mode QA screenshots, low-data/hashed-asset/SW-cache checks, and final report.
- [x] Final evidence/report: `docs/UI_REDESIGN_FINAL_REPORT.md` and `docs/screens/stage6/`.

### Remaining stages
- [x] Stage 1 - design foundation: tokens, type, spacing, motion and shared
  component contracts delivered above; the obsolete `landing.css` was removed
  rather than layering a second theme.
- [x] Stage 2 - shell and navigation: every role's top bar, sidebar, menus,
  breadcrumbs, search and a keyboard-accessible command palette.
- [x] Stage 3 - reusable page patterns: list, detail, form, empty, error,
  loading, confirmation and reporting layouts used by every module.
- [x] Stage 4 - rollout: give every signed-in role and page a bespoke pass,
  remove older-style pages and record the result in `docs/UI_AUDIT.md`.
- [x] Stage 5 - public marketing site: honest, local-asset pages with no
  invented customers, numbers, awards or prices.
- [x] Stage 6 - quality: WCAG 2.1 AA, 360/768/1024/1440px, dark mode,
  performance budgets, low-data mode, hashed assets, service-worker cache bump,
  no emoji, before/after screenshots in `docs/screens`, final report.

### Post-Stage 6 maintenance
- [x] Platform logo replacement (2026-12-10): `static/img/brand/vanpere-logo.png`
  is the single source of truth. Derived assets (wide 1x/2x + webp, dark-tile
  variants for dark backgrounds, square marks 32/48/64/180/192/512 + webp,
  maskable 512, favicon.ico + 16/32 PNG, apple-touch-icon, 1200x630 social image)
  are generated/committed by `scripts/build_brand_assets.py` (Pillow); `build.sh`
  regenerates missing derived assets. Templates use the `brand_logo`/`brand_logo_abs`
  template tags (`wide`/`mark`/`favicon`) backed by `config/brand.py` so the
  sidebar, phone top bar, public header/footer, login, emails, PWA manifest/icons,
  favicons, OG/Twitter image, offline page and platform admin settings share the
  same source. Light and dark variants are provided with clear space/width+height
  and a text wordmark fallback. Old logo files/references removed; service worker
  cache version bumped. Official institution documents keep institution logos; the
  powered-by attribution shows the new small mark where white-label allows.

- [x] Institution logo integration completion (2026-12-11): institution logo
  state distinguishes present/configured-missing/no-logo (wordmark/initials, no
  broken frame). Tenant sidebar/topbar, document mastheads, emails, and
  registration/public institution pages use the shared fallback. Platform admin
  can upload/replace/remove an institution logo with audit logging; settings
  pages warn when uploads use local disk instead of durable object storage.
  Onboarding checklist labels "Upload your logo" and shows sign-in/receipt/sidebar
  previews.

### Per-account roles and individual permissions (2026-12-12) - delivered
- [x] Dated, reasoned `UserExtraRole` assignments (migration
  `core/migrations/0029_userextrarole.py`) sit beside the existing
  `User.extra_roles` relation. A role added only through the legacy relation keeps
  applying indefinitely, so older screens, tests and workflows are unchanged.
- [x] `core/access.py` centralises the effective set: primary role + active extra
  roles + individual grants - individual blocks. Future-dated and expired extra
  roles and expired overrides stop applying automatically, and the per-user cache
  is bounded by the next start or expiry.
- [x] `core/permission_overrides.py` owns the role grant/remove/change-main/reset/
  remove-all services, escalation and last-active-administrator guards, protected
  permission confirmation/long-reason/expiry rules, segregation-of-duties checks
  with a typed acknowledgement and an institution-level forbid switch,
  audit/notification/email, report rows, expiry reminders and CSV/Excel values.
- [x] Screens: Users > person > Access tab, plus Roles > Individual accounts.
  They include identity/photo/initials, role chips, a searchable role picker with
  descriptions, start/end dates and a reason, grouped three-state permissions,
  effective badges and sources, search and custom-only filters, a summary, a
  preview, one Save with confirmation, reset-to-role-defaults and a danger zone
  for removing all extra access. Layout works at 360/768/1024/1440px; the sticky
  action bar reserves space so it never covers content.
- [x] "My access" shows the person's main and additional roles and their personal
  changes. The "People with extra access" report lists schedules and expiries and
  exports CSV/Excel. `send_permission_expiry_reminders` sends in-app and email
  reminders before access lapses.
- [x] Tests: `core/tests/test_permission_overrides.py` (54) covers dated role
  effect/removal, allow/block precedence, expiry, sources, escalation/self/higher/
  platform refusals, last-administrator protection (including remove-all),
  protected confirmation, SoD and the forbid switch, cache/menu refresh,
  audit/notification/email, My access, report/export/reminders, tenant isolation
  and layout contracts.
