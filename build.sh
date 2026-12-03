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

python manage.py collectstatic --noinput || fail "collectstatic failed"

# Create or repair the main platform administrator. This is idempotent and
# does nothing when PLATFORM_ADMIN_USERNAME / _EMAIL / _PASSWORD are not set.
python manage.py ensure_platform_admin || fail "could not ensure the platform administrator"

echo "Build complete: migrations, static files and the platform admin are ready."
