# Vanpere UI audit

This is the written record of the Vanpere interface redesign: the palette it
standardises on, the accessibility and honesty rules it enforces, what was
actually rebuilt, and what was deliberately left alone. It is a review document,
not a feature list. Where a claim can be tested, the test that proves it is
named.

The redesign changes presentation only. It moves no URL, permission, database
model or business rule.

## 1. Brand system

One navy-led palette replaces the earlier brown public theme and green/marigold
app theme. The raw colours live in `static/css/tokens.css` as `--brand-*` and
are never referenced directly by a component; components use the semantic
`--color-*` roles, so light and dark themes are a token swap.

| Name | Hex | Role |
| --- | --- | --- |
| Midnight Navy | `#243B53` | Primary text, sidebar, primary buttons, browser theme colour |
| Warm Ivory | `#F8F6F1` | Page background, text on navy |
| Coral | `#F28B68` | Accent, active states, illustration highlights |
| Teal | `#55A99B` | Success and positive chart series |
| Lavender | `#A99AE8` | Secondary chart series and calm metadata |
| Golden Yellow | `#F2C66D` | Warning and attention chart series |
| Soft Blue | `#8CB9DD` | Informational chart series and links in dark mode |
| White | `#FFFFFF` | Cards and elevated surfaces |

The browser and PWA theme colour is navy `#243B53` on public and signed-in
pages. The generated manifest (`/manifest.json`) and the checked-in
`static/manifest.json` placeholder both report navy. Institution-level branding
can still override receipts and documents, but the product shell keeps this
palette.

## 2. Tokens

`static/css/tokens.css` is the single source for:

- **Colour** – raw brand palette, semantic roles (`--color-bg`, `--color-ink`,
  `--color-primary`, `--color-accent`, state colours), and legacy aliases used
  by older templates. The legacy names resolve to the new palette; they are kept
  so an untouched page still renders correctly.
- **Type** – Figtree with a system fallback, a compact type scale from
  `--text-xs` to `--text-2xl`, and tight heading leading.
- **Spacing and layout** – `--space-1` to `--space-12`, the `272px` sidebar,
  `68px` top bar and `1200px` content width.
- **Shape and depth** – eight to twenty-four pixel radii, pill radius, four
  shadow steps tinted navy, and the focus ring.
- **Motion** – 150/200/250 ms durations and a single easing curve, all set to
  zero under `prefers-reduced-motion: reduce`.

Dark mode redefines the semantic roles only. It does not duplicate component
CSS. The prepaint script sets `.dark` before first paint, so there is no light
flash.

## 3. Contrast and focus

Automated tests in `core/tests/test_public_theme.py` parse the real stylesheet
and compute WCAG contrast ratios for both themes.

- **Text** – every tested ink/muted/brand/state pair reaches at least **4.5:1**.
  Tested pairs include ink on background, surface and surface-2; muted text;
  primary and accent button foreground/background; and success, error and
  warning text on their tinted backgrounds.
- **UI borders** – `--line-strong` is checked against fields and the page
  background at **3:1** minimum, in light and dark themes.
- **Focus** – a visible `4px` outline with `3px` offset. The light-theme outline
  is `#b45232`; the dark-theme outline is `#f2a387`. Both are checked against
  their page background at **3:1** minimum.
- **Colour is never the only signal** – alerts carry an icon as well as colour;
  the current navigation item uses text weight, a bar and a dot as well as
  colour.

## 4. Accessibility rules applied

- A skip link and labelled navigation landmark on the signed-in shell.
- `aria-current="page"` on the active navigation item.
- Real buttons with `aria-expanded`/`aria-controls` for the sidebar, drawer and
  chart-table toggles.
- Decorative icons render `aria-hidden="true"`; standalone icons carry a
  registry `aria-label`.
- No emoji is typed into templates. Emails and printable documents still call
  `strip_emoji()`, and tests scan rendered dashboards for emoji.
- Charts always have an accessible table fallback with the same figures. The
  fallback stays visible in low-data mode.
- Low-data mode hides chart canvases and illustrations, not the whole card, so
  the numbers remain available.
- Login photography sits under a text overlay that keeps the headline readable;
  the images are decorative and never carry required information.
- Motion respects `prefers-reduced-motion`.
- Forms keep visible labels; the icon registry does not replace text labels.

## 5. Honesty rule for figures

No dashboard invents a number. `core/tests/test_role_dashboards.py` signs in as
each real role and checks the page that role lands on:

- the response is 200, or a deliberate 403 where the role lacks the code;
- stat cards match independent database counts and sums;
- chart labels and values are parsed from the rendered `data-chart-*` JSON and
  compared with a separate aggregation query;
- the table fallback repeats the same figures;
- finance, records and at-risk sections appear only for roles that hold the
  relevant permission code.

Platform administration is covered separately with a real `main_admin` account
and the application chart is compared with `InstitutionApplication` rows.

## 6. Redesigned surfaces

### Individually rebuilt

| Surface | Template(s) | Notes |
| --- | --- | --- |
| Signed-in shell | `templates/base.html` | New sidebar, top bar, mobile tabs, focus and aria states |
| Public shell | `templates/public_base.html` | Navy/ivory/coral public header and footer |
| Login and landing | `templates/registration/login.html` | Split layout, photo overlay, audience cards, mobile-first |
| Role dashboard | `templates/academics/role_dashboard.html` | Role-specific heading, stat cards, charts, at-risk list |
| Staff dashboard | `templates/academics/staff_dashboard.html` | Permission-aware finance and class charts |
| Student portal | `templates/academics/student_portal.html` | Cards, next class, fees, attendance, notices |
| Lecturer portal | `templates/academics/lecturer_portal.html` | Teaching load, classes, materials, calendar |
| Parent portal | `templates/academics/parent_portal.html` | Children, fees, attendance, notices |
| Platform dashboard | `templates/platform_admin/dashboard.html` | Institution counts and application chart |
| Application status | `templates/platform_admin/apply_status.html` | Calm status timeline |
| Institution settings | `templates/core/institution_settings.html` | Branding section behind `admin.manage_branding` |
| Shared components | `templates/components/*.html` | Stat card, data table, chart card, empty state, modal, tabs, timeline, uploader, and others |
| HTML email | `templates/emails/*.html` | Navy/ivory/coral, readable without images |
| Error and empty states | shared templates | Plain language, icon plus text |

### Covered by the shared system, not individually redesigned

Every other signed-in page inherits the tokens, shell, typography, buttons,
tables, forms and icon registry, so it is visually consistent, but it was not
given a page-specific layout pass and was not manually audited. This includes
the admissions, finance, examinations, library, health, counselling, boarding,
transport, catering, careers, sports, research, labs, ICT, operations, API and
platform-admin sub-pages. Treat those as "consistent, not bespoke" rather than
"finished".

## 7. Page weight and query counts

Measured on the same local SQLite copy (13 users, 6 students, 7 invoices, 5
payments) with the cache cleared before each page. "Before" is commit
`f3e6f56`; "after" is this branch. KB is uncompressed server-rendered HTML.

| Page | Before queries | Before KB | After queries | After KB |
| --- | ---: | ---: | ---: | ---: |
| Public login | 8 | 26.4 | 8 | 26.2 |
| Admin dashboard (`/dashboard/`) | 29 | 22.3 | 50 | 65.1 |
| Admin insights (`/insights/`) | 47 | 24.8 | 55 | 67.9 |
| Student portal | 102 | 12.7 | 96 | 29.0 |
| Lecturer portal | 37 | 10.5 | 41 | 28.6 |
| Parent portal | 36 | 7.7 | 36 | 20.4 |

First-load static assets, uncompressed:

| Surface | Before | After |
| --- | ---: | ---: |
| App shell CSS + JS (no charts) | 87.1 KB | 142.8 KB |
| Public login CSS + JS | 51.9 KB | 108.7 KB |
| Chart.js bundle, chart pages only | 0 KB | 208.0 KB |

The HTML growth is the visible redesign: stat cards, accessible tables, inline
SVG icons and empty states. The admin dashboard's extra queries come from the
new money/attendance summary and the two chart datasets. The student portal
shed six queries while gaining the richer layout. The admin dashboard remains
above the project's 25-query target; reducing it is follow-up performance work,
not a UI-only change, and no business logic was altered to hide it.

## 8. Caching and assets

The service worker is generated at `/sw.js` with a cache name derived from the
resolved static URLs and their file contents (`vanpere-shell-<hash>`). New CSS
or JS therefore produces a new cache, and old caches are deleted on activation.
Signed-in HTML is never cached. See `docs/ASSETS.md` for the asset inventory.

## 9. Test evidence

| Check | Result |
| --- | --- |
| Targeted UI trio (public theme, dashboards/search, role dashboards) | 90 passed |
| Static asset and low-data tests (`core/tests/test_ui_assets.py`) | 4 passed |
| Full suite | 1,971 passed |
| `ruff check .` | clean |
| `makemigrations --check --dry-run` | No changes detected |
| Template mojibake scan | no occurrences |
| Static 404 scan (templates, CSS, brand constants, manifest icons) | no missing files |

## 10. Known limitations

- The admin dashboard is over the query budget recorded in
  `measure_performance`.
- App shell and public first-load assets grew; compression and hashed caching
  apply in production, but the uncompressed files are larger.
- Only the surfaces listed in section 6 had a bespoke design pass. The rest
  inherit the system and should be checked page by page before a public launch.
- The brand wordmark and favicon are still placeholders on the new palette. The
  final approved artwork should replace the files listed in `docs/ASSETS.md`.

## 11. Production image audit (Stage 0, 2026-12-04)

The missing-image report was reproduced with `DEBUG=False`, the production
static settings and `STORAGE_BACKEND=s3` backed by a dummy bucket, then crawled
across the public pages and all six signed-in roles: **600 page views, 8 unique
static image URLs, 0 image 404s and 0 empty image sources or favicon links**.

The visible failure was not a 404. `config.brand._uploaded_logos()` merged empty
`brand_logo_public`, `brand_logo_app` and `brand_favicon` settings over the
bundled defaults, so every page emitted `<link rel="icon" href="">`. An
institution logo whose database path pointed at a file that was never copied to
production storage produced a broken frame for the same reason. The audit also
checked `.gitignore`, untracked files, Linux filename case, the generated
landing variants, hashed names, local-only media and the service-worker shell;
the committed filenames are lowercase and every static reference matches their
case.

The fixes are presentation-only:

- A platform upload replaces the bundled artwork only when the stored file
  exists. Missing uploads fall back to the checked-in wordmark and favicon.
- `core.uploads.stored_file_exists()` caches a storage existence check, and
  `forget_stored_file()` clears it when an upload is deleted.
- Institution logo URLs are empty when the file is absent, so the sidebar
  reveals the institution initials through the shared image fallback.
- Any `img[data-image-fallback]` that fails to load is hidden and its designed
  fallback is revealed. Institution settings and the setup wizard no longer
  hard-code `src=""`, and platform settings previews are guarded the same way.
- `build.sh` regenerates the responsive landing variants before
  `collectstatic`, so a deploy cannot ship a reference to a variant it did not
  build.

Regression tests: `config/tests/test_brand.py` (empty and missing uploads keep
the bundled assets; public and signed-in pages never emit an empty favicon or
`img` source), `core/tests/test_ui_assets.py` (exact filename case in templates,
CSS, brand constants and manifest; every generated landing variant exists; no
template hard-codes an empty image source), plus rendered-page checks in
`core/tests/test_logo.py` and `core/tests/test_wizard.py`.

The crawl also exposed unrelated page errors: the Django admin add-user page
raises `FieldError` for `usable_password`, `/me/data-access/` raises a
`FieldError` for `guardian`, and a few module URLs return 404 or 403 for roles
that do not hold them. None are image failures and none were changed in this
stage.

## 12. Design foundation (Stage 1, 2026-12-04)

Stage 1 builds on the existing navy/ivory/coral system rather than replacing it.
No URL, permission, model or business rule changed.

### Type

- Figtree is now **self-hosted** in `static/fonts/figtree/` as two variable
  WOFF2 subsets (Latin and Latin Extended, weights 400-800) with the licence in
  `OFL.txt`. `tokens.css` declares both with `font-display: swap`, and the app,
  public and login heads preload the Latin file. There is no third-party font
  host anywhere in the templates or stylesheets.
- The scale adds `--text-display`, `--leading-snug`, `--leading-relaxed`,
  named weights and `--font-display` without renaming the existing
  `--text-xs` … `--text-2xl` steps, so untouched pages keep working.
- Money, counts, stat values and right-aligned table cells use
  `font-variant-numeric: tabular-nums lining-nums` via the `--numeric` token.
- `.eyebrow`, `.display` and `.lede` are shared editorial helpers for both the
  signed-in and public surfaces.

### Colour, shape and depth

- The semantic navy/ivory/coral roles stay the only colours a component uses.
  Legacy `--navy`, `--blue`, `--muted` and `--side-*` names remain aliases.
- Cards settle at **16px** radius; buttons use 12px; dialogs and hero panels
  keep the 24px step.
- Shadows are layered — a tight contact shadow plus a wide ambient shadow — so
  cards lift without the heavy single-shadow look. Dark mode has its own
  layered set.
- The default button is **navy** (primary). `ghost` is the secondary style and
  coral is reserved for `.btn.accent` and for state meaning such as unread
  notices, warning bars and the active navigation marker.

### Layout and motion

- The page shell keeps the `1200px` content width (raised to `1280px` at
  1440px), 4/8px spacing steps and 272px navigation rail.
- `.page > .head` is the one page-header pattern: eyebrow, title, supporting
  line, right-aligned quick actions and a hairline rule. It was already used by
  the role, student, parent and lecturer dashboards, so the refinement lands
  everywhere without per-page markup.
- Section tabs, breadcrumbs in the top bar, skeletons, toasts and empty states
  keep their existing markup and tokens.
- Page entry is a 250ms fade/rise; all motion is disabled under
  `prefers-reduced-motion: reduce`.

### Evidence

- `docs/screens/stage1/` holds 1440px screenshots for the public login page and
  the admin, registrar, bursar, lecturer, student and parent workspaces, plus
  390px public/student views and one dark-mode dashboard.
- A headless Chrome check confirmed Figtree loads from
  `/static/fonts/figtree/figtree-latin-400-800.woff2` with no failed requests,
  the computed card radius is 16px, the primary button is navy
  `rgb(36, 59, 83)`, the page header rule is present and stat values report
  `lining-nums tabular-nums`.
- `core/tests/test_ui_assets.py::TypographyFoundationTests` protects the
  self-hosted font, the swap rule, the absence of third-party font hosts, the
  display/numeric tokens and the 150-250ms motion band.

### Known follow-up (resolved in Stage 2)

- The 768-1440px top-bar overflow noted during Stage 1 is fixed in Stage 2 by a
  single non-wrapping action row, progressive hiding of optional controls, and a
  right-aligned/viewport-bounded quick-actions panel.

## 13. App shell and navigation (Stage 2, 2026-12-07)

- **Breadcrumb:** semantic `<nav aria-label="Breadcrumb">` with icon, workspace
  kicker and hierarchy trail (`.crumb-home` / `.crumb-sep` / `.crumb-title`).
- **Top bar:** one non-wrapping row; closed dropdown panels are removed from
  layout flow; quick-actions panel is right-aligned and capped to the viewport.
  Optional controls hide progressively (settings/help icons, feedback text,
  profile text, then the search field gives way to a command/search icon).
- **Command palette:** native `<dialog>` opened by the search trigger or
  `Ctrl/Cmd+K`. It collects existing sidebar links, quick actions, profile,
  feedback and the theme action from the DOM (no backend endpoint). Keyboard
  support: arrows/Home/End move the active option, Enter activates, Escape
  closes and restores focus, active option is exposed via
  `aria-activedescendant`.
- **No-JS fallback:** the global search form keeps its real
  `action="/search/"` and `name="q"` submission; on small screens without JS a
  plain search link is shown. The palette script only enhances the form.
- **Permission gate:** the global-search row and form are rendered only when
  `search.global` is present; navigation/actions remain available to every role.
- **Dropdown accessibility:** topbar dropdowns declare `aria-haspopup="menu"`
  and keep `aria-expanded` in sync; Escape closes and returns focus; outside
  pointer closes; opening one closes others.

### Evidence

- Playwright (headless Chrome) confirmed `scrollWidth == innerWidth` for admin,
  registrar, bursar, lecturer, student and parent at 360/390/768/1024/1440 on
  representative routes.
- Keyboard check: Ctrl+K opens palette, typing filters results, arrow/End move
  selection, Escape closes and restores focus to the triggering element.
- No-JS mobile check: command button hidden, plain `/search/` link visible,
  sidebar remains available.
- Screenshots: `docs/screens/stage2/topbar-1440.png`,
  `topbar-768.png`, `topbar-390.png`, `palette-open.png`,
  `palette-filtering.png`, `palette-dark.png`, `palette-mobile.png`.
- Automated checks: `core/tests/test_command_palette.py` (18 tests) plus
  existing navigation/UI asset/brand suites; full suite **2066 passed, 1
  skipped**; `ruff check .` clean; `makemigrations --check --dry-run` no
  changes.


## 14. Reusable page patterns (Stage 3, 2026-12-07)

### Pattern contract (reusable, server-rendered)

- **List pattern:** `.page-header` + `.filter-bar` (GET, no-JS submit) + `.data-table`/`.tbl`/`.table-wrap` with explicit empty state (`.empty-state` or `.table-empty-row`) and optional export/pagination. `data_table` keeps JS enhancement hooks (`data-data-table`, search/filter/pagination) but renders usable markup without JS.
- **Detail pattern:** `.page-header` + `.detail-list` key/value grid (`.detail-item`, optional `.detail-item-full`) inside card/section blocks; status uses `.status-pill` variants.
- **Form pattern:** `.form-section`/`.fieldset` + `.form-grid` + `.field` + `.form-actions` (primary submit, secondary cancel/back). `form_fieldset.html` fixed to render field includes with explicit arguments.
- **Empty pattern:** `components/empty_state.html` (icon, title, text/message, optional action) for no-data states.
- **Error pattern:** existing `errors/page.html` + `errors/detail.html` + `errors/inline.html` remain the canonical server-rendered error surfaces; `errors/page.html` mojibake title separator fixed.
- **Loading pattern:** `components/loading_skeleton.html` with `role="status"`/`aria-label` and line/table/cards/detail variants; skeleton motion disabled under reduced-motion.
- **Confirmation pattern:** `components/confirm_panel.html` provides a no-JS POST confirmation form with cancel path; `components/confirm_dialog.html` remains available for JS-triggered modal confirmations.
- **Reporting pattern:** `.report-layout` + `.report-header` + `.filter-bar` + `.report-summary` + `.report-table-wrap` for filterable/exportable summary tables.

### Evidence

- Automated: `core/tests/test_page_patterns.py` (14 passed) validates component rendering, confirmation POST/cancel, no-mojibake guards, and CSS selector contract.
- Regression: command-palette/navigation/UI-assets/brand suites passed (78 tests); full suite **2080 passed, 1 skipped, 236 warnings**.
- Visual: `docs/screens/stage3/stage3-patterns-desktop.png`, `docs/screens/stage3/stage3-patterns-mobile.png`.

### Stage 4 rollout notes

- Older signed-in pages still contain ad-hoc layouts (e.g. student search/detail/report templates) and should be migrated to these patterns during Stage 4.
- `data_table` is safe-by-default (escaped cell values); pages needing rich HTML cells should use a dedicated row-rendering pattern during rollout rather than disabling escaping globally.


## 15. Role rollout (Stage 4, 2026-12-07)

### What was rolled out (this pass)

- **Shared shell (all signed-in roles):** Stage 2 shell/navigation/command palette applies to every role (admin, registrar, bursar, lecturer, student, parent) with permission-safe global search.
- **Admin / Registrar / Bursar (student records):** `templates/academics/student_search.html` redesigned to the list pattern (page header, filter bar, preserved `#q/#results/#empty/initSearch()` hooks). `templates/academics/student_detail.html` redesigned to detail/report-pattern sections (page header/actions, finance summary, table-wrap empty rows, form actions) and mojibake removed (`A�`, `�?""` -> clean separators/placeholders).
- **Registrar / Lecturer (assessment reporting):** `templates/academics/marks_report.html` redesigned to report pattern (page header/actions, filter bar, summary cards, table-wrap). `templates/academics/student_report.html` mojibake cleaned (broken separators/placeholders) without changing report logic.
- **Bursar / Finance:** `templates/finance/expenses_report.html` and `templates/finance/refunds_report.html` redesigned to report pattern (page header, export actions, summary/table-wrap/empty rows).
- **Student / Parent / Lecturer portals:** already using shared component patterns (`stat_card`, `chart_card`, `empty_state`) from prior passes; left functionally intact.
- **Error/auth surfaces:** `templates/errors/page.html` mojibake fixed; 403 already uses the shared empty-state/card pattern.

### Role coverage record

| Role | Key surfaces reviewed/rolled | Status |
|---|---|---|
| Admin | Shell, command palette, student search/detail, report/finance report access | Rolled (shared + key pages) |
| Registrar | Shell, student search/detail, marks report, student report | Rolled (shared + key pages) |
| Bursar | Shell, student detail finance actions, expenses/refunds reports | Rolled (shared + key pages) |
| Lecturer | Shell, marks/report surfaces (mojibake cleanup), portal uses shared components | Rolled (shared + key pages) |
| Student | Shell, portal uses shared components, student report mojibake cleanup | Rolled (shared + key pages) |
| Parent | Shell, portal uses shared components | Rolled (shared) |

### Remaining old-style pages (deferred to follow-up rollout)

- Many module-internal templates still use ad-hoc `h1 + table + inline form` markup (academics/finance/other apps). They inherit the Stage 1/2 shell and Stage 3 CSS contracts but have not all been individually rebuilt.
- Stage 5 (public marketing) and Stage 6 (quality pass) are still pending; Stage 6 should include a final sweep for remaining mojibake and per-page consistency.


## 16. Public marketing site (Stage 5, 2026-12-07)

- **Scope:** `templates/public_base.html`, `templates/public/learn*.html`, `templates/public/about.html`, `templates/public/institution.html`, `core/learn.py`, pricing/contact demo form.
- **Honesty check:** no invented customer names, customer counts, student counts, awards, testimonials, or prices. Pricing/contact page states that no price list is published and requests a demo/proposal instead.
- **Assets:** local/static assets only (self-hosted Figtree, local CSS/JS, local landing images). OG image uses local static landing asset.
- **Fixes:** removed mojibake separators in public base title/OG title, learn page titles, and learn-page demo success message.
- **Verification:** public/learn/about/demo targeted tests passed (154 passed, 1927 deselected).


## 17. Quality pass (Stage 6, 2026-12-08)

- **No emoji:** swept templates/static/css/static/js/docs/core for emoji literals. Fixed `static/css/app.css` done-step marker from literal checkmark to CSS escape (`\2713`). No emoji literals in product templates/public pages.
- **Accessibility/responsive:** semantic shell landmarks, skip link, keyboard palette/dropdown behavior, focus-visible styles, and loading `role="status"` retained. Responsive evidence captured at 360/768/1024/1440 plus dark mode in `docs/screens/stage6/`.
- **Dark mode/low-data/performance:** token-driven dark theme active; low-data CSS rules present; Figtree self-hosted with `font-display: swap`; production static storage uses WhiteNoise compressed manifest (`config/settings.py`).
- **Service worker cache:** cache name is content-hash derived (`core/views.py` `_shell_cache_name`), so shell changes bump cache automatically.
- **Final report:** `docs/UI_REDESIGN_FINAL_REPORT.md`.
