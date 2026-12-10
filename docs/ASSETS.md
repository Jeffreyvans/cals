# Vanpere asset guide

Every visible asset in Vanpere is stored locally. Nothing is fetched from a CDN
at runtime, so a school on a slow or filtered connection still sees the same
pages. This document lists the files, licences and rules for changing them.

## 1. Palette

The palette is defined once in `static/css/tokens.css` and mirrored for
server-side branding in `config/brand.py`. Do not hard-code a new colour in a
template or component; use a token.

| Token | Hex | Where it is used |
| --- | --- | --- |
| Midnight Navy | `#243B53` | Text, sidebar, primary button, theme colour |
| Warm Ivory | `#F8F6F1` | Page background, text on navy |
| Coral | `#F28B68` | Accent, active states |
| Teal | `#55A99B` | Success, positive series |
| Lavender | `#A99AE8` | Secondary series |
| Golden Yellow | `#F2C66D` | Warning, attention series |
| Soft Blue | `#8CB9DD` | Info, links in dark mode |
| White | `#FFFFFF` | Cards and raised surfaces |

`config/brand.py` exposes `COLOUR_NAVY`, `COLOUR_IVORY`, `COLOUR_CORAL` and
`COLOUR_TEAL`. The older `COLOUR_BROWN`, `COLOUR_GREEN` and `COLOUR_MARIGOLD`
names remain as aliases so existing deployments and templates keep working; they
now return the navy/coral palette rather than brown and green.

## 2. Brand files

All paths are relative to `static/` unless shown otherwise.

| File | Size | Purpose |
| --- | --- | --- |
| `img/brand/vanpere-logo.png` | ~203 KB | Source-of-truth platform logo (do not hand-edit; regenerate derivatives from it) |
| `img/brand/vanpere-logo-wide.png` / `-2x.png` | ~11-24 KB | Horizontal logo for light backgrounds (1x/2x) |
| `img/brand/vanpere-logo-wide-dark.png` / `-2x.png` | ~12-25 KB | Logo on light tile for dark backgrounds (1x/2x) |
| `img/brand/vanpere-mark-*.png` | ~0.5-30 KB | Square mark/icon sizes (32/48/64/180/192/512) |
| `img/brand/vanpere-mark-512-maskable.png` | ~29 KB | Maskable PWA icon (safe padding) |
| `img/brand/favicon.ico` / `favicon-32.png` / `favicon-16.png` | ~0.5-1.3 KB | Favicons |
| `img/brand/apple-touch-icon.png` | ~10 KB | Apple touch icon |
| `img/brand/vanpere-social-1200x630.png` | ~41 KB | Social share image (Open Graph/Twitter) |

Regenerate derived brand assets with `python scripts/build_brand_assets.py`.
| `manifest.json` | — | Checked-in PWA placeholder; browsers use `/manifest.json` |

The wordmarks and favicon are **placeholders** drawn on the correct palette. The
file names are stable keys used by `config/brand.py`, the manifest and tests, so
replace the contents rather than renaming the files. If final artwork has a
different shape, keep the same viewBox where possible and keep the accessible
`aria-label="Vanpere"`.

A platform administrator can upload a PNG, JPG or WebP logo in Platform
settings. That replaces the bundled public wordmark at runtime; SVG uploads are
refused on purpose because an uploaded SVG can carry script. Institution logos
are stored and resized by `core/logo.py`.

An upload is used only while its file really exists in the configured media
storage. A database row can outlive its file after a storage change or a local
to production move, so `stored_file_exists()` checks the bucket before a URL is
rendered. A missing platform upload falls back to the bundled wordmark and
favicon; a missing institution logo returns no URL and the shell shows the
institution's initials instead of a broken frame. Deleting an upload clears the
cached existence answer.

### Replacing the wordmark

1. Keep `viewBox="0 0 260 56"` and the `Vanpere` label unless the artwork needs
   a different ratio.
2. Use `#243B53` for light surfaces and `#F8F6F1` for navy surfaces.
3. Update nothing in Python unless the path changes.
4. Run `python -m pytest core/tests/test_ui_assets.py config/tests/test_brand.py`.

### Replacing the favicon

The favicon is an SVG referenced by `{% brand_favicon_url %}`. Keep a square
`viewBox`, a navy background and enough padding that the mark survives a
16x16 render. Do not reference an external font in the favicon.

## 3. Typography

The interface uses **Figtree** with `ui-sans-serif, system-ui, Segoe UI, Roboto,
Arial` as the fallback stack. Figtree is self-hosted, so no request leaves the
site for a font host.

| File | Size | Purpose |
| --- | --- | --- |
| `fonts/figtree/figtree-latin-400-800.woff2` | ~20 KB | Variable Latin face, weights 400-800 |
| `fonts/figtree/figtree-latin-ext-400-800.woff2` | ~10 KB | Variable Latin Extended face |
| `fonts/figtree/OFL.txt` | ~4 KB | SIL Open Font License for the two files |

`static/css/tokens.css` declares both faces with `font-display: swap`,
`font-weight: 400 800` and the standard Latin/Latin Extended `unicode-range`
split. The URL is relative (`../fonts/...`) so hashed production storage
rewrites it with the rest of the stylesheet. `base.html`, `public_base.html`
and the login page preload the Latin file to reduce the swap window. The
preload and the `@font-face` rules are covered by
`core/tests/test_ui_assets.py::TypographyFoundationTests`.

The display, body and small-label sizes live beside the font in
`tokens.css` (`--text-display`, `--text-2xl` … `--text-xs`). Money, counts and
table figures use `font-variant-numeric: tabular-nums lining-nums` through the
`--numeric` token so columns never jump as values change.
Monospace uses the platform UI monospace stack.

Headings use tighter tracking and leading from `--tracking-tight` and
`--leading-tight`. Body text uses `--leading` for calm, readable density.

## 4. Icons

- **Source:** Lucide, copied into `static/icons/lucide/` (98 SVG files).
- **Licence:** ISC. The licence text is in `static/icons/lucide/LICENSE` and is
  reproduced below in section 7.
- **Registry:** `core/icons.py` maps a concept key such as `"fees"` to a Lucide
  file stem and an accessible label. Templates call `{% icon "fees" %}`; they
  never name a file.
- **Rendering:** the SVG body is inlined so it inherits `currentColor`, stroke
  width and size from CSS. There is no sprite request and no CDN.
- **Accessibility:** a decorative icon emits `aria-hidden="true"`. A standalone
  icon (`standalone=True`) emits `role="img"` and an `aria-label`, and omits
  `aria-hidden`. The icon-only public menu button uses this form.
- **Fallback:** an unknown key resolves to the `info` icon, so a typo never
  breaks a page.

### Adding an icon

1. Add the Lucide SVG to `static/icons/lucide/<stem>.svg`.
2. Add a concept entry to `ICON_REGISTRY` in `core/icons.py`:
   `"concept": ("<stem>", "Accessible label")`.
3. Use `{% icon "concept" %}` in a template. Do not paste SVG markup into a
   template.
4. If the icon is the only content of a control, pass `standalone=True` and a
   label, or give the button its own `aria-label`.
5. Run `python -m pytest core/tests/test_navigation_shell.py -k icon`.

Do not use emoji in templates, email subjects or PDFs. Emails and printable
documents call `strip_emoji()`; HTML email icons come from the registry.

## 5. Photography and illustrations

| Asset | Notes |
| --- | --- |
| `img/landing/hero-classroom-{640,1040}.{webp,jpg}` | Login/landing hero |
| `img/landing/audience-*-{480,960}.{webp,jpg}` | Primary, secondary, college and vocational cards |
| `img/landing/originals/*.jpg` | Source images, not served to browsers |

- Every generated landing file is below 200 KB.
- `scripts/build_landing_images.py` rebuilds the WebP and JPEG widths from the
  originals. Re-run it after replacing an original. `build.sh` runs it before
  `collectstatic`, so a deploy cannot reference a variant the build did not
  produce.
- Templates offer WebP first and fall back to JPEG, and check existence with the
  `static_exists` filter before rendering a `<picture>`.
- Login photography is decorative and never carries information that is not
  also in text. The hero uses a text overlay with sufficient contrast.
- Illustrations are inline SVG or CSS, so they inherit theme colours. In
  low-data mode they are hidden along with charts.

Commercial photography must have a licence that covers the deployment. Keep the
receipt with the original file. Do not add a stock image whose licence forbids
redistribution.

## 6. Caching and delivery

- **Service worker:** generated at `/sw.js`. The cache name is
  `vanpere-shell-<hash>`, derived from the resolved static URLs and their file
  contents. A CSS or JS change produces a new cache; old caches are deleted on
  activation. Signed-in HTML and POST requests are never cached.
- **Shell list:** `SHELL_FILES` in `core/views.py` names the CSS and JS that are
  precached. Add a new shared file there if it must work offline.
- **Hashed storage:** production uses WhiteNoise with a hashed static manifest
  after `collectstatic`. Development serves the plain files. Do not hard-code a
  hashed filename in a template; always use `{% static %}`.
- **Chart.js:** vendored at `static/vendor/chartjs/chart.umd.js` and loaded only
  on pages with charts. It is never part of the base shell.
- **Manifest:** `static/manifest.json` is a placeholder for tools that read the
  file directly. Browsers use the generated route so a rename in
  `config/brand.py` flows through.

### Adding a new static asset

1. Put the file under `static/` in the matching folder (`img/`, `icons/`,
   `vendor/`).
2. Reference it with `{% static 'path/from/static' %}`; never write
   `/static/...` by hand.
3. If it is part of the offline shell, add it to `SHELL_FILES`.
4. If it is a generated responsive image, add it to
   `scripts/build_landing_images.py`.
5. Run `python -m pytest core/tests/test_ui_assets.py` to prove the reference
   resolves and no 404 is introduced.
6. Record the licence in this file for any third-party file.

## 7. Licences

**Lucide** (`static/icons/lucide/`):

```
ISC License

Copyright (c) for portions of Lucide are held by Cole Bemis 2013-2022 as part of
Feather (MIT). All other copyright (c) for Lucide are held by Lucide
Contributors 2022.

Permission to use, copy, modify, and/or distribute this software for any purpose
with or without fee is hereby granted, provided that the above copyright notice
and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH
REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND
FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT,
INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS
OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER
TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF
THIS SOFTWARE.
```

**Chart.js** (`static/vendor/chartjs/`): MIT. The licence text ships beside the
bundle as `static/vendor/chartjs/LICENSE.md`.

**Figtree** (`static/fonts/figtree/`): SIL Open Font License 1.1. The full
licence ships beside the font as `static/fonts/figtree/OFL.txt`. Keep the
licence file when replacing or regenerating the WOFF2 subsets.
