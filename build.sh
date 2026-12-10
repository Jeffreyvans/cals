#!/usr/bin/env bash
# Render runs this on every deploy, before the web process starts.
set -o errexit
set -o nounset
set -o pipefail

fail() {
  echo "BUILD FAILED: $1" >&2
  echo "Deployment stopped. The previous release is still the active one." >&2
  exit 1
}

pip install --upgrade pip || fail "could not upgrade pip"
pip install -r requirements.txt || fail "could not install Python requirements"

# Migrate before collecting static files: a broken migration must not leave a
# newly built, half-deployed release behind. Render does not start this build's
# web process when the build exits non-zero.
python manage.py migrate --noinput || fail "database migration failed; see the Django traceback above"

# Rebuild the responsive landing images from their committed originals. The
# generated variants are committed too, but regenerating here means a deploy can
# never ship a template that references a variant the build did not produce.
python scripts/build_landing_images.py || fail "could not build the responsive landing images"

# Regenerate brand logo derivatives when missing (source of truth is
# static/img/brand/vanpere-logo.png). Generated files are committed, but this
# keeps a deploy from shipping a missing derived asset.
if [ ! -f static/img/brand/vanpere-logo-wide.png ] || [ ! -f static/img/brand/favicon.ico ] || [ ! -f static/img/brand/vanpere-mark-512-maskable.png ]; then
  python scripts/build_brand_assets.py || fail "could not build the brand logo assets"
fi

python manage.py collectstatic --noinput || fail "collectstatic failed"

# Create or repair the main platform administrator. This is idempotent and
# does nothing when PLATFORM_ADMIN_USERNAME / _EMAIL / _PASSWORD are not set.
python manage.py ensure_platform_admin || fail "could not ensure the platform administrator"

echo "Build complete: migrations, static files and the platform admin are ready."
