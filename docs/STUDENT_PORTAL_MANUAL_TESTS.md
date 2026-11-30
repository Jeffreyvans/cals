# Student portal extension — manual test report

This report covers the 17 groups added in the `studentportal` app on 2026-11-30.
Every group is controlled by its own `InstitutionModule` switch. All switches
start **off**, so an existing institution keeps its current screens. Automated
coverage lives in `studentportal/tests/test_portal.py`; this document explains
how to reproduce the important behaviour by hand.

## Before you start

1. Run the site locally and sign in as a platform administrator.
2. Open `/platform/institutions/<id>/modules/` and switch on the modules you
   want to test. Switch one off again to confirm its page returns 404 and its
   `/me/more/` link disappears.
3. Use two institutions and two students. A student from institution A must get
   404 on a UUID token belonging to institution B.
4. Useful staff roles/permissions:
   - `notices.post` for tasks and quick links.
   - `finance.receive_payment` for gateways, proof and missing payments.
   - `academics.manage_courses` for evaluation setup; `academics.view_reports`
     for aggregate results.
   - `students.view_all` for document review; `students.edit` for detail
     corrections; `boarding.manage` for residence; `counselling.manage` for
     slots/contacts; `careers.manage` for employment review; `catering.manage`
     for meal eligibility.
5. Seed a programme, current academic year/term, course and enrolment, an
   invoice, and (where needed) an LMS course site, library book, hostel/room,
   bank statement line and SchoolSettings row. Student-owned new records carry
   UUID tokens in `/portal/...` URLs; existing invoice IDs are unchanged.
6. Institution settings JSON used by a few screens:
   - `document_fees`: `{"transcript": "25.00", ...}`
   - `e_resources`: `[{"title": "...", "url": "..."}]`
   - `residence_rules`: plain text.
   - `student_email_domain` and `webmail_url` for institutional email.
7. For EcoCash/bank callbacks set `ECOCASH_SECRET` / `BANK_PAYMENT_SECRET` in
   settings. Signed callbacks are described under group 4.

### Global checks to repeat after each group

- At a 390×844 viewport, page content stays inside the screen, headings and
  buttons are readable, and forms can be completed without horizontal scroll.
- A student cannot open a staff route (403/redirect); staff cannot open a
  student-owned route unless they also have the student role.
- Nothing from a switched-off module appears on `/me/` or `/me/more/`.
- No student number or raw primary key is used in a student-owned record URL.

## 1. Action-required tasks (`student_tasks`)

- **Setup:** as `notices.post` staff, open `/portal/tasks/manage/` and create one
  task for Everyone, one for the student's programme, one for their class and
  one for the individual student. Tick *active* and set a due date.
- **Student check:** open `/portal/tasks/`. Only tasks aimed at that student are
  listed, with overdue tasks first. Add a note and mark one complete. It moves
  out of the outstanding list into the completed list.
- **Negative check:** use the other student's token in a completion POST; the
  request is denied. Set a task inactive; it disappears from the page.

## 2. Pinned notices and quick links (`student_notices`)

- **Setup:** publish two existing announcements, pin one. As `notices.post`
  staff, add an active quick link at `/portal/notices/quick-links/`.
- **Student check:** `/me/` shows the pinned announcement first and the quick
  link; `/portal/notices/` shows the full list.
- **Switch-off check:** disable `student_notices`. Existing announcements stay
  visible on `/me/`; only the new pinning/link panel and links disappear.

## 3. Programme history (`student_programmes`)

- **Setup:** create `ProgrammeHistory` rows for one student in `current`,
  `repeat`, `transfer`, `change` and `completed` states.
- **Student check:** `/portal/programmes/` defaults to the current tab. Click
  each tab and confirm only that state's rows appear and they belong only to
  the signed-in student. The fee link appears only when `finance` is on.
- **Negative check:** a history row for the other student never appears.

## 4. Extra online payment options (`student_fees_extra`)

- **Gateway options:** as `finance.receive_payment` staff, open
  `/portal/payments/gateways/` and enable `ecocash` and/or `bank` with
  instructions. With the module off, `/finance/pay-online/<invoice_id>/` offers
  Paynow only. With it on, only enabled rows are offered.
- **Local instruction flow:** start a payment with
  `/finance/pay-online/<invoice_id>/?gateway=ecocash` (or `bank`). The page shows
  the generated reference and instructions rather than redirecting externally.
- **Signed callback:** POST to `/finance/ecocash/webhook/` (or `/bank/webhook/`)
  with `reference`, `amount`, `status=paid` and `signature`. The signature is
  the lowercase HMAC-SHA256 hex of `key=value&key=value...` over the sorted
  fields except `signature`/`hash`, using the matching secret. A bad signature
  returns 502 and changes nothing; replaying the same good callback credits the
  invoice only once.

## 5. Proof of payment (`student_fees_extra`)

- **Student check:** open `/portal/payments/proof/new/`, select own invoice,
  enter reference/amount/date/bank and attach a receipt.
  `/portal/payments/proof/mine/` lists it with status Pending.
- **Staff check:** bursar opens `/portal/payments/proof/queue/`, verifies the
  document and approves. The invoice balance falls by the proof amount, one
  balanced journal entry and one receipt are created, and another approval is
  rejected.
- **Negative check:** a proof against another student's invoice is rejected and
  creates no payment. A rejected proof leaves the invoice untouched.

## 6. Missing-payment tracing (`student_fees_extra`)

- **Setup:** seed a bank statement line with a unique reference and amount.
- **Student check:** submit that reference at `/portal/payments/missing/`. It is
  linked to a payment and the line is marked matched.
- **Ticket fallback:** submit an unknown reference with two possible lines; a
  `MP-...` ticket opens instead of guessing. The bursar sees it at
  `/portal/payments/missing/queue/` and can resolve it.

## 7. Anonymous evaluations (`student_evaluations`)

- **Setup:** as `academics.manage_courses` staff, create an evaluation at
  `/portal/evaluations/manage/`, add rating and comment questions at
  `/portal/evaluations/manage/<uuid>/`, and link it to the student's course or
  lecturer.
- **Student check:** `/portal/evaluations/` lists only open forms for enrolled
  courses or the student's lecturer. Fill one and submit. It moves to completed
  and cannot be submitted twice.
- **Results check:** as `academics.view_reports` staff, open
  `/portal/evaluations/<uuid>/results/`. Ratings are averaged and comments are
  shown, but no student name, username or completion list is exposed.

## 8. Evaluation requirement before results (`student_results_gate`)

- **Setup:** enable `student_evaluations` and `student_results_gate`, set
  `SchoolSettings.evaluation_results_gate = True` and add an explanation. Leave
  an evaluation for the current term outstanding.
- **Student check:** `/me/report/` shows the "Evaluation first" notice and the
  explanation, with **no marks** and no mark text in the page. Complete the
  evaluation at `/portal/evaluations/`; the report then shows the released
  marks. Fee withholding remains a separate rule and is unaffected.
- **Switch-off check:** disable either switch; the gate disappears and existing
  release rules apply as before.

## 9. Official document requests (`student_document_requests`)

- **Setup:** set `document_fees` in the institution settings (for example
  `transcript: 25.00`).
- **Student check:** submit a transcript request at
  `/portal/documents/requests/`. It shows **Awaiting payment** and an invoice
  for the published fee. Open the UUID detail page; the URL has a UUID token,
  not the student number or record ID.
- **Staff check:** `/portal/documents/review/` refuses approval while the
  invoice is unpaid. Pay the invoice through the normal finance flow; approval
  then succeeds, and *issue* makes the document ready. Download the PDF from
  the student detail page and verify it carries a verification URL.
- **Negative check:** a zero-fee request can be approved without an invoice;
  another student cannot open the UUID detail page.

## 10. Accommodation (`student_residence`)

- **Setup:** also enable `boarding`; create an active hostel and room and set
  `residence_rules`.
- **Student check:** `/portal/residence/` shows the rules. Submit an
  application with a preferred hostel, then submit a room-change or check-out
  request against it.
- **Staff check:** `/portal/residence/manage/` approves/rejects the application
  or allocates a room. Allocation raises an invoice where the hostel price
  applies. Room-change/check-out requests can be set to Approved, Rejected or
  Done.
- **Switch-off check:** with `boarding` off, `/portal/residence/` returns 404.

## 11. Learning hub (`student_learning`)

- **Setup:** also enable `lms` and `library`; create a published course site,
  section and content item for an enrolled course, one unpublished item, one
  item for a course the student is not on, and a live session. Add a library
  book and a loan. Put a sample resource in `e_resources`.
- **Student check:** `/portal/learning/` shows enrolled-course materials and
  live sessions, library search results, loans and e-resources. Search by
  title/author/ISBN; renew a loan and check the new due date.
- **Negative check:** hidden content, unpublished sections/sites and materials
  for non-enrolled courses do not appear. With `lms` or `library` switched off,
  their sections stay empty.

## 12. Wellbeing appointments (`student_wellbeing`)

- **Setup:** enable `student_wellbeing` and set
  `SchoolSettings.wellbeing_enabled = True`. As `counselling.manage` staff, open
  `/portal/wellbeing/slots/` and add a future slot with capacity 1, and add an
  emergency contact at `/portal/wellbeing/contacts/`.
- **Student check:** `/portal/wellbeing/` shows the slot and contact. Book the
  slot; the student sees it under their appointments.
- **Negative check:** a second student booking the same slot gets a capacity
  error. With `wellbeing_enabled` false, the page returns 404. The booking does
  not appear on the dashboard or in general notification logs.

## 13. Personal detail corrections (`student_detail_changes`)

- **Student check:** at `/portal/details/`, choose name, contact, ID number or
  next of kin, enter the proposed value, attach supporting evidence and submit.
- **Staff check:** as `students.edit` staff, open `/portal/details/review/`.
  Approve a name change and confirm the user's first/last name changed. A
  second approval is rejected; a rejection requires a reason.
- **Negative check:** the current value shown on the form comes from the
  signed-in student's own record.

## 14. Consent centre (`student_consent_centre`)

- **Student check:** `/portal/consent/` shows the version `2026-11-30` text for
  publicity, sponsor, marketing and partners. Save choices, then change one and
  save again. The history now has two rows: the earlier one withdrawn and the
  newer one current. Download the CSV from `/portal/consent/export/` and check
  the version, answer, timestamps, withdrawal and guardian columns.
- **"Who can see" check:** `/portal/consent/who-can-see/` lists where each
  category may be used, with no health/counselling disclosure.
- **Minor check:** set a student's date of birth under 18. Saving without a
  guardian name and relationship is rejected; adding them succeeds and is
  recorded on the choice.

## 15. Student services (`student_services`)

- **Employment:** student submits an application at `/portal/services/`. As
  `careers.manage` staff, review it at `/portal/services/review/` and approve,
  decline or shortlist with a note.
- **Meals:** as `catering.manage` staff, mark eligibility and an expiry date at
  `/portal/services/meals/`. The student page shows only the latest eligibility.
- **Bank referral:** student submits a referral at `/portal/services/`; the
  page confirms the bank will contact them directly. No staff approval is
  needed for this referral.

## 16. Institutional email (`student_email`)

- **Setup:** set `student_email_domain` and optionally `webmail_url` in the
  institution settings.
- **Student check:** `/portal/email/` displays the constructed
  `username@domain` address and the webmail link. Remove the domain setting and
  confirm the page falls back with a clear "not configured" message rather than
  inventing an address.
- **Sign-out check:** with `student_security` also on, the "Signed-in devices"
  form appears here (see group 17).

## 17. Sign out everywhere (`student_security`)

- **Setup:** sign in as the same student in two browsers/devices and keep one
  browser for the check.
- **Student check:** from `/portal/email/`, submit **Sign out everywhere else**.
  The current browser stays signed in and sees the number of other sessions
  removed. On the next request in the second browser, it is signed out and
  redirected to login.

## Cross-cutting checks

### Switch isolation and tenant safety

- Disable one module at `/platform/institutions/<id>/modules/`; its student and
  staff routes return 404 and its dashboard/links vanish. Other modules keep
  working.
- Sign in as a student of institution B and open every UUID URL captured from
  institution A; all return 404. Confirm no record was created in the wrong
  tenant.
- Confirm staff-only routes return 403 for a plain student and student routes
  do not expose another student's data.

### Automated regression suite

Run:

```bash
python -m ruff check .
python manage.py check
python manage.py makemigrations --check --dry-run
python -m pytest -q studentportal/tests/test_portal.py
python -m pytest -q
```

The focused suite checks permissions, tenant isolation, exactly-once ledger
posting, missing-payment matching, evaluation gating without mark leakage,
anonymous answer storage, request workflows, consent versioning/withdrawal,
phone viewport rendering and query/size budgets. The full suite must pass with
no new failures; locally the only expected `manage.py check` warning is
`core.email.W001` (console email backend).
