"""Per-account permission overrides and the screens that manage them."""

from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.access import permission_codes_for, user_has_code
from core.models import (
    AuditEntry,
    Institution,
    Notification,
    OutboundMessage,
    Permission,
    Role,
    RolePermission,
    UserPermissionOverride,
)
from core.permission_overrides import (
    PROTECTED_MIN_REASON,
    bulk_apply,
    can_manage_account,
    custom_permission_report,
    describe_permissions,
    expire_overrides,
    reset_overrides,
    set_override,
    soon_expiring_overrides,
    validate_change,
)
from core.roles import ensure_roles

User = get_user_model()

REASON = "Cover for a colleague who is on approved leave"
SHORT_REASON = "too short"


def clear_cached_codes(user):
    if hasattr(user, "_permission_codes"):
        delattr(user, "_permission_codes")


class PermissionOverrideBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.inst = Institution.objects.create(
            name="Alpha School", slug="alpha", type="secondary"
        )
        ensure_roles(cls.inst)
        cls.other_inst = Institution.objects.create(
            name="Beta School", slug="beta", type="secondary"
        )
        ensure_roles(cls.other_inst)

        def make(username, role, institution=None, **extra):
            return User.objects.create_user(
                username,
                password="pw123456",
                role=role,
                institution=institution or cls.inst,
                **extra,
            )

        cls.admin = make("boss", "admin")
        cls.registrar = make("reg", "registrar", email="reg@example.com")
        cls.bursar = make("bur", "bursar")
        cls.lecturer = make("lec", "lecturer", email="lec@example.com")
        cls.other_lecturer = make("lec2", "lecturer", email="lec2@example.com")
        cls.foreign = make("foreign", "lecturer", institution=cls.other_inst)

    def login(self, user):
        self.client.force_login(user)


class EffectivePermissionTests(PermissionOverrideBase):
    def test_a_role_alone_provides_the_baseline(self):
        self.assertTrue(user_has_code(self.bursar, "finance.receive_payment"))
        self.assertFalse(user_has_code(self.lecturer, "finance.receive_payment"))

    def test_a_grant_adds_one_permission_to_one_account(self):
        self.assertFalse(user_has_code(self.lecturer, "library.borrow"))
        set_override(
            self.admin, self.lecturer, "library.borrow", "grant", REASON
        )
        clear_cached_codes(self.lecturer)
        self.assertTrue(user_has_code(self.lecturer, "library.borrow"))
        # The other lecturer is untouched.
        clear_cached_codes(self.other_lecturer)
        self.assertFalse(user_has_code(self.other_lecturer, "library.borrow"))

    def test_a_block_removes_a_permission_the_role_carries(self):
        self.assertTrue(user_has_code(self.registrar, "reports.view_at_risk"))
        set_override(
            self.admin, self.registrar, "reports.view_at_risk", "deny", REASON
        )
        clear_cached_codes(self.registrar)
        self.assertFalse(user_has_code(self.registrar, "reports.view_at_risk"))

    def test_a_block_beats_a_grant(self):
        set_override(
            self.admin, self.lecturer, "library.borrow", "grant", REASON
        )
        set_override(
            self.admin, self.lecturer, "library.borrow", "deny", REASON
        )
        clear_cached_codes(self.lecturer)
        self.assertFalse(user_has_code(self.lecturer, "library.borrow"))
        override = UserPermissionOverride.all_objects.get(
            institution=self.inst, user=self.lecturer
        )
        self.assertEqual(override.effect, UserPermissionOverride.Effect.DENY)

    def test_an_expired_override_stops_applying(self):
        row = set_override(
            self.admin,
            self.lecturer,
            "library.borrow",
            "grant",
            REASON,
            expires_at=timezone.now() + timedelta(days=2),
        )
        clear_cached_codes(self.lecturer)
        self.assertTrue(user_has_code(self.lecturer, "library.borrow"))
        row.expires_at = timezone.now() - timedelta(minutes=1)
        row.save(update_fields=["expires_at"])
        clear_cached_codes(self.lecturer)
        self.assertTrue(row.is_expired)
        self.assertFalse(user_has_code(self.lecturer, "library.borrow"))

    def test_extra_roles_count_as_part_of_the_baseline(self):
        role = Role.objects.create(
            institution=self.inst, name="Library desk", code="library_desk"
        )
        RolePermission.objects.create(
            role=role, permission=Permission.objects.get(code="library.borrow")
        )
        self.lecturer.extra_roles.add(role)
        clear_cached_codes(self.lecturer)
        self.assertTrue(user_has_code(self.lecturer, "library.borrow"))

    def test_a_change_invalidates_the_cached_codes_on_the_user_object(self):
        self.assertFalse(user_has_code(self.lecturer, "library.borrow"))
        set_override(
            self.admin, self.lecturer, "library.borrow", "grant", REASON
        )
        # No manual cache clear: the service must refresh the object it edited.
        self.assertTrue(user_has_code(self.lecturer, "library.borrow"))

    def test_the_account_page_reflects_an_override_immediately(self):
        set_override(
            self.admin, self.lecturer, "library.borrow", "grant", REASON
        )
        description = describe_permissions(self.lecturer)
        entry = next(
            row
            for group in description["groups"]
            for row in group["permissions"]
            if row["code"] == "library.borrow"
        )
        self.assertEqual(entry["state"], "allow")
        self.assertTrue(entry["effective"])
        self.assertEqual(description["additions"], 1)


class SafeguardTests(PermissionOverrideBase):
    def test_an_actor_cannot_edit_their_own_permissions(self):
        with self.assertRaises(ValidationError):
            validate_change(
                self.admin, self.admin, "library.borrow", "grant", REASON
            )

    def test_an_actor_cannot_edit_a_higher_level_account(self):
        root = User.objects.create_user(
            "root2",
            password="pw123456",
            role="admin",
            institution=self.inst,
            is_superuser=True,
        )
        with self.assertRaises(ValidationError):
            validate_change(
                self.admin, root, "library.borrow", "grant", REASON
            )

    def test_a_permission_the_actor_does_not_hold_cannot_be_granted(self):
        empty_role = Role.objects.create(
            institution=self.inst, name="No rights", code="no_rights"
        )
        manager_role = Role.objects.create(
            institution=self.inst, name="Permission manager", code="perm_manager"
        )
        RolePermission.objects.create(
            role=manager_role,
            permission=Permission.objects.get(code="admin.manage_permissions"),
        )
        manager = User.objects.create_user(
            "manager",
            password="pw123456",
            role="staff",
            institution=self.inst,
            primary_role=manager_role,
        )
        target = User.objects.create_user(
            "empty",
            password="pw123456",
            role="staff",
            institution=self.inst,
            primary_role=empty_role,
        )
        with self.assertRaises(ValidationError):
            validate_change(
                manager, target, "finance.receive_payment", "grant", REASON
            )

    def test_platform_permissions_are_never_granted_inside_an_institution(self):
        with self.assertRaises(ValidationError):
            validate_change(
                self.admin,
                self.lecturer,
                "admin.create_institutions",
                "grant",
                REASON,
                confirm_sensitive=True,
            )

    def test_a_protected_permission_needs_a_long_reason_and_confirmation(self):
        with self.assertRaises(ValidationError):
            validate_change(
                self.admin,
                self.registrar,
                "students.view_all",
                "deny",
                SHORT_REASON,
                confirm_sensitive=True,
            )
        with self.assertRaises(ValidationError):
            validate_change(
                self.admin,
                self.registrar,
                "students.view_all",
                "deny",
                REASON,
                confirm_sensitive=False,
            )
        checked = validate_change(
            self.admin,
            self.registrar,
            "students.view_all",
            "deny",
            REASON,
            confirm_sensitive=True,
        )
        self.assertGreaterEqual(len(checked["reason"]), PROTECTED_MIN_REASON)

    def test_the_last_active_administrator_cannot_lose_admin_access(self):
        inst = Institution.objects.create(
            name="Solo School", slug="solo", type="secondary"
        )
        ensure_roles(inst)
        target = User.objects.create_user(
            "solo_admin",
            password="pw123456",
            role="admin",
            institution=inst,
        )
        actor = User.objects.create_user(
            "sleeping_admin",
            password="pw123456",
            role="admin",
            institution=inst,
            is_active=False,
        )
        with self.assertRaises(ValidationError):
            validate_change(
                actor,
                target,
                "admin.manage_roles",
                "deny",
                REASON,
                confirm_sensitive=True,
            )

    def test_the_actor_and_target_must_share_an_institution(self):
        allowed, message = can_manage_account(self.admin, self.foreign)
        self.assertFalse(allowed)
        self.assertIn("another institution", message)
        with self.assertRaises(ValidationError):
            validate_change(
                self.admin, self.foreign, "library.borrow", "grant", REASON
            )


class AuditAndNotificationTests(PermissionOverrideBase):
    def test_a_change_is_audited_and_the_person_is_told_without_secrets(self):
        secret_reason = "Cover while password=SuperSecret123 and token=abc123xyz"
        set_override(
            self.admin, self.lecturer, "library.borrow", "grant", secret_reason
        )
        entry = AuditEntry.all_objects.get(action="permission.override_granted")
        self.assertEqual(entry.actor, self.admin)
        self.assertEqual(entry.object_id, str(self.lecturer.pk))
        self.assertEqual(entry.after["permission"], "library.borrow")
        self.assertNotIn("SuperSecret123", str(entry.after))
        self.assertNotIn("abc123xyz", str(entry.after))

        notice = Notification.objects.get(user=self.lecturer)
        self.assertEqual(notice.category, "permissions")
        self.assertIn("library.borrow", notice.body)
        self.assertNotIn("SuperSecret123", notice.body)
        self.assertNotIn("abc123xyz", notice.body)

        message = OutboundMessage.objects.get(recipient=self.lecturer.email)
        self.assertEqual(message.email_type, "permission_changed")
        self.assertIn("library.borrow", message.body)
        self.assertNotIn("SuperSecret123", message.body)
        self.assertNotIn("pw123456", message.body)

    def test_reset_audits_every_removed_override(self):
        set_override(
            self.admin, self.lecturer, "library.borrow", "grant", REASON
        )
        set_override(
            self.admin, self.lecturer, "library.manage", "grant", REASON
        )
        removed = reset_overrides(self.admin, self.lecturer, REASON)
        self.assertEqual(removed, 2)
        self.assertFalse(
            UserPermissionOverride.all_objects.filter(user=self.lecturer).exists()
        )
        entry = AuditEntry.all_objects.get(action="permission.overrides_reset")
        self.assertEqual(len(entry.before["overrides"]), 2)

    def test_expired_overrides_are_audited_notified_and_removed(self):
        row = set_override(
            self.admin,
            self.lecturer,
            "library.borrow",
            "grant",
            REASON,
            expires_at=timezone.now() + timedelta(days=1),
        )
        row.expires_at = timezone.now() - timedelta(minutes=1)
        row.save(update_fields=["expires_at"])
        Notification.objects.filter(user=self.lecturer).delete()
        OutboundMessage.objects.all().delete()

        removed = expire_overrides()

        self.assertEqual(removed, 1)
        self.assertFalse(
            UserPermissionOverride.all_objects.filter(pk=row.pk).exists()
        )
        self.assertTrue(
            AuditEntry.all_objects.filter(
                action="permission.override_expired"
            ).exists()
        )
        self.assertTrue(Notification.objects.filter(user=self.lecturer).exists())
        self.assertTrue(
            OutboundMessage.objects.filter(
                recipient=self.lecturer.email, email_type="permission_changed"
            ).exists()
        )


class AccountScreensTests(PermissionOverrideBase):
    def test_the_accounts_tab_can_be_searched_and_filtered(self):
        self.login(self.admin)
        set_override(
            self.admin, self.lecturer, "library.borrow", "grant", REASON
        )
        base = reverse("role_list")

        resp = self.client.get(base, {"tab": "accounts", "q": "lec2"})
        self.assertContains(resp, "lec2")
        self.assertNotContains(resp, "reg@example.com")

        registrar_role = Role.objects.get(
            institution=self.inst, code="registrar"
        )
        resp = self.client.get(
            base, {"tab": "accounts", "role": registrar_role.pk}
        )
        self.assertContains(resp, "reg@example.com")
        self.assertNotContains(resp, "lec@example.com")

        resp = self.client.get(base, {"tab": "accounts", "custom": "1"})
        self.assertContains(resp, "lec@example.com")
        self.assertNotContains(resp, "reg@example.com")

    def test_a_role_manager_without_permission_rights_only_sees_roles(self):
        role = Role.objects.create(
            institution=self.inst, name="Role manager", code="role_manager"
        )
        RolePermission.objects.create(
            role=role, permission=Permission.objects.get(code="admin.manage_roles")
        )
        user = User.objects.create_user(
            "rolemanager",
            password="pw123456",
            role="staff",
            institution=self.inst,
            primary_role=role,
        )
        self.login(user)
        resp = self.client.get(reverse("role_list"), {"tab": "accounts"})
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, "Individual accounts</a>")
        self.assertNotContains(resp, "data-select-all")

    def test_the_user_permission_page_previews_before_saving(self):
        self.login(self.admin)
        resp = self.client.post(
            reverse("user_permissions", args=[self.lecturer.pk]),
            {"action": "preview", "reason": REASON, "state_library.borrow": "allow"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Will change")
        self.assertFalse(
            UserPermissionOverride.all_objects.filter(user=self.lecturer).exists()
        )

        resp = self.client.post(
            reverse("user_permissions", args=[self.lecturer.pk]),
            {"action": "apply", "reason": REASON, "state_library.borrow": "allow"},
        )
        self.assertRedirects(
            resp, reverse("user_permissions", args=[self.lecturer.pk])
        )
        self.assertTrue(
            UserPermissionOverride.all_objects.filter(
                user=self.lecturer, permission__code="library.borrow"
            ).exists()
        )

    def test_my_permissions_is_read_only_and_shows_personal_changes(self):
        set_override(
            self.admin, self.lecturer, "library.borrow", "grant", REASON
        )
        self.login(self.lecturer)
        resp = self.client.get(reverse("my_permissions"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "library.borrow")
        self.assertContains(resp, "Allowed")
        self.assertNotContains(resp, 'name="state_library.borrow"')

    def test_a_foreign_account_is_not_found(self):
        self.login(self.admin)
        resp = self.client.get(
            reverse("user_permissions", args=[self.foreign.pk])
        )
        self.assertEqual(resp.status_code, 404)


class BulkAndReportTests(PermissionOverrideBase):
    def test_bulk_apply_reports_each_account(self):
        results = bulk_apply(
            self.admin,
            [self.lecturer, self.other_lecturer],
            "library.borrow",
            "grant",
            REASON,
        )
        self.assertEqual(len(results), 2)
        self.assertTrue(all(row["allowed"] for row in results))
        self.assertEqual(
            UserPermissionOverride.all_objects.filter(
                permission__code="library.borrow"
            ).count(),
            2,
        )
        self.assertTrue(
            AuditEntry.all_objects.filter(action="permission.bulk_applied").exists()
        )

    def test_bulk_page_previews_then_applies(self):
        self.login(self.admin)
        url = reverse("permission_bulk")
        selected = {"users": [str(self.lecturer.pk), str(self.other_lecturer.pk)]}
        params = {
            **selected,
            "action": "preview",
            "code": "library.borrow",
            "effect": "grant",
            "reason": REASON,
        }
        resp = self.client.post(url, params)
        self.assertContains(resp, "Nothing has been saved yet")
        self.assertFalse(
            UserPermissionOverride.all_objects.filter(user=self.lecturer).exists()
        )

        params["action"] = "apply"
        resp = self.client.post(url, params)
        self.assertContains(resp, "updated")
        self.assertEqual(
            UserPermissionOverride.all_objects.filter(
                permission__code="library.borrow"
            ).count(),
            2,
        )

    def test_the_report_lists_custom_accounts_and_exports_csv_and_excel(self):
        set_override(
            self.admin, self.lecturer, "library.borrow", "grant", REASON
        )
        self.login(self.admin)
        report = self.client.get(reverse("permission_report"))
        self.assertEqual(report.status_code, 200)
        self.assertContains(report, "lec@example.com")

        csv_resp = self.client.get(
            reverse("permission_report_export", args=["csv"])
        )
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp["Content-Type"])
        self.assertIn(b"library.borrow", csv_resp.content)

        xlsx_resp = self.client.get(
            reverse("permission_report_export", args=["xlsx"])
        )
        self.assertEqual(xlsx_resp.status_code, 200)
        self.assertTrue(xlsx_resp.content.startswith(b"PK"))

    def test_soon_expiring_overrides_appear_in_the_report_data(self):
        set_override(
            self.admin,
            self.lecturer,
            "library.borrow",
            "grant",
            REASON,
            expires_at=timezone.now() + timedelta(days=10),
        )
        self.assertEqual(
            list(soon_expiring_overrides(self.inst).values_list(
                "permission__code", flat=True
            )),
            ["library.borrow"],
        )
        rows = custom_permission_report(self.inst)
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["expiring"])

    def test_clearing_expired_overrides_only_touches_this_institution(self):
        permission = Permission.objects.get(code="library.borrow")
        past = timezone.now() - timedelta(days=1)
        here = UserPermissionOverride.all_objects.create(
            institution=self.inst,
            user=self.lecturer,
            permission=permission,
            effect=UserPermissionOverride.Effect.GRANT,
            reason=REASON,
            granted_by=None,
            expires_at=past,
        )
        there = UserPermissionOverride.all_objects.create(
            institution=self.other_inst,
            user=self.foreign,
            permission=permission,
            effect=UserPermissionOverride.Effect.GRANT,
            reason=REASON,
            granted_by=None,
            expires_at=past,
        )
        self.login(self.admin)
        response = self.client.post(
            reverse("permission_report"), {"action": "expire"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(
            UserPermissionOverride.all_objects.filter(pk=here.pk).exists()
        )
        self.assertTrue(
            UserPermissionOverride.all_objects.filter(pk=there.pk).exists()
        )

    def test_overrides_never_follow_a_person_into_another_institution(self):
        # A row stored for the other institution is invisible in this one even
        # when the same account id is queried.
        other_staff = User.objects.create_user(
            "otherstaff",
            password="pw123456",
            role="lecturer",
            institution=self.other_inst,
        )
        UserPermissionOverride.all_objects.create(
            institution=self.other_inst,
            user=other_staff,
            permission=Permission.objects.get(code="library.borrow"),
            effect=UserPermissionOverride.Effect.GRANT,
            reason=REASON,
            granted_by=None,
        )
        clear_cached_codes(other_staff)
        self.assertIn("library.borrow", permission_codes_for(other_staff))
        clear_cached_codes(self.lecturer)
        self.assertNotIn("library.borrow", permission_codes_for(self.lecturer))
        # The report is also scoped: an Alpha administrator must not see a
        # Beta account just because the Beta row exists.
        self.assertEqual(custom_permission_report(self.inst), [])
        other_rows = custom_permission_report(self.other_inst)
        self.assertEqual(len(other_rows), 1)
        self.assertEqual(other_rows[0]["user"], other_staff)
