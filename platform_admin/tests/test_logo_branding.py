"""Platform-admin institution logo management and onboarding previews."""

from __future__ import annotations

import shutil
import tempfile
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils.functional import empty
from PIL import Image

from core.logo import save_logo
from core.models import Role
from core.roles import ensure_roles
from platform_admin.models import PlatformAuditLog

from .base import PlatformTestBase

User = get_user_model()


def _image_bytes(fmt="PNG", size=(400, 400), colour=(20, 58, 138)):
    buffer = BytesIO()
    Image.new("RGB", size, colour).save(buffer, format=fmt)
    return buffer.getvalue()


def _upload(name="logo.png", data=None, content_type="image/png"):
    return SimpleUploadedFile(name, data if data is not None else _image_bytes(), content_type)


class PlatformInstitutionLogoTests(PlatformTestBase):
    def setUp(self):
        super().setUp()
        self.media_root = tempfile.mkdtemp(prefix="edusphere-media-")
        self._media_override = override_settings(MEDIA_ROOT=self.media_root)
        self._media_override.enable()
        default_storage._wrapped = empty

    def tearDown(self):
        self._media_override.disable()
        default_storage._wrapped = empty
        shutil.rmtree(self.media_root, ignore_errors=True)
        super().tearDown()

    def _institution_admin(self, institution, username):
        ensure_roles(institution)
        user = User.objects.create_user(
            username,
            password="pw123456",
            role="admin",
            institution=institution,
        )
        user.primary_role = Role.all_objects.get(
            institution=institution, code="institution_admin"
        )
        user.save(update_fields=["primary_role"])
        return user

    def test_platform_admin_can_upload_replace_and_remove_logo(self):
        self.login(self.main)
        inst = self.inst

        upload = self.client.post(
            reverse("platform_admin:institution_detail", args=[inst.pk]),
            {"action": "branding", "logo": _upload("alpha.png")},
        )
        self.assertEqual(upload.status_code, 302)
        inst.refresh_from_db()
        first = dict(inst.settings["logo"])
        self.assertTrue(inst.logo.name.startswith(f"institutions/{inst.slug}/logos/"))
        self.assertTrue(
            PlatformAuditLog.objects.filter(
                action="institution.logo_updated", institution=inst
            ).exists()
        )

        replace = self.client.post(
            reverse("platform_admin:institution_detail", args=[inst.pk]),
            {"action": "branding", "logo": _upload("alpha2.png")},
        )
        self.assertEqual(replace.status_code, 302)
        inst.refresh_from_db()
        second = dict(inst.settings["logo"])
        self.assertNotEqual(first["512"], second["512"])
        for name in first.values():
            self.assertFalse(default_storage.exists(name), name)

        remove = self.client.post(
            reverse("platform_admin:institution_detail", args=[inst.pk]),
            {"action": "branding", "remove_logo": "1"},
        )
        self.assertEqual(remove.status_code, 302)
        inst.refresh_from_db()
        self.assertFalse(inst.logo)
        self.assertNotIn("logo", inst.settings or {})
        for name in second.values():
            self.assertFalse(default_storage.exists(name), name)
        self.assertTrue(
            PlatformAuditLog.objects.filter(
                action="institution.logo_removed", institution=inst
            ).exists()
        )

    def test_invalid_logo_is_rejected_without_saving(self):
        self.login(self.main)
        inst = self.inst
        response = self.client.post(
            reverse("platform_admin:institution_detail", args=[inst.pk]),
            {
                "action": "branding",
                "logo": _upload("tiny.png", _image_bytes(size=(50, 50))),
            },
            follow=True,
        )
        self.assertContains(response, "at least 200")
        inst.refresh_from_db()
        self.assertFalse(inst.logo)

    def test_storage_warning_shown_on_platform_and_institution_settings(self):
        self.login(self.main)
        inst = self.inst
        detail = self.client.get(
            reverse("platform_admin:institution_detail", args=[inst.pk])
        )
        self.assertContains(detail, "Uploads are not stored durably.")

        inst_admin = self._institution_admin(inst, "alpha_brand_admin2")
        self.client.force_login(inst_admin)
        settings_page = self.client.get(reverse("institution_settings"))
        self.assertContains(settings_page, "Uploads are not stored durably.")

    def test_onboarding_checklist_shows_upload_logo_and_previews(self):
        self.login(self.main)
        inst = self.inst
        page = self.client.get(
            reverse("platform_admin:institution_detail", args=[inst.pk])
        )
        self.assertContains(page, "Upload your logo")
        self.assertContains(page, "Sign-in page")
        self.assertContains(page, "Receipt")
        self.assertContains(page, "Sidebar")
        self.assertContains(page, "logo-preview-card")

        save_logo(inst, _upload())
        inst.refresh_from_db()
        page = self.client.get(
            reverse("platform_admin:institution_detail", args=[inst.pk])
        )
        self.assertContains(page, f"institutions/{inst.slug}/logos/")
        self.assertContains(page, "This is how your logo appears")

    def test_logo_is_isolated_between_institutions(self):
        self.login(self.main)
        alpha = self.inst
        beta = self.other
        self.client.post(
            reverse("platform_admin:institution_detail", args=[alpha.pk]),
            {"action": "branding", "logo": _upload("alpha.png")},
        )
        alpha.refresh_from_db()
        beta.refresh_from_db()
        self.assertTrue(alpha.logo)
        self.assertFalse(beta.logo)
        self.assertTrue(alpha.logo.name.startswith(f"institutions/{alpha.slug}/"))

        detail = self.client.get(
            reverse("platform_admin:institution_detail", args=[beta.pk])
        )
        # Beta page should show its own initials, not alpha's stored file.
        self.assertNotContains(detail, f"institutions/{alpha.slug}/logos/")
        self.assertContains(detail, beta.name)
