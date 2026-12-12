"""Per-account permission overrides and the screens that manage them."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from django.conf import settings as django_settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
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
    UserExtraRole,
    UserPermissionOverride,
)
from core.permission_overrides import (
    PROTECTED_MIN_REASON,
    add_extra_role,
    available_roles,
    bulk_apply,
    can_manage_account,
    custom_permission_report,
    describe_permissions,
    expire_overrides,
    extra_role_badge,
    extra_roles_for_account,
    remove_all_extra_access,
    remove_extra_role,
    reset_overrides,
    send_expiry_reminders,
    set_override,
    set_primary_role,
    soon_expiring_extra_roles,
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

    def make_role(self, name, code, *permission_codes, institution=None):
        role = Role.all_objects.create(
            institution=institution or self.inst, name=name, code=code
        )
        for permission_code in permission_codes:
            RolePermission.objects.create(
                role=role,
                permission=Permission.objects.get(code=permission_code),
            )
        return role

    def read_text(self, relative):
        return (Path(django_settings.BASE_DIR) / relative).read_text(encoding="utf-8")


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
            expires_at=timezone.now() + timedelta(days=30),
        )
        self.assertGreaterEqual(len(checked["reason"]), PROTECTED_MIN_REASON)
        self.assertIsNotNone(checked["expires_at"])

    def test_a_protected_permission_requires_an_expiry_date(self):
        with self.assertRaises(ValidationError):
            validate_change(
                self.admin,
                self.registrar,
                "students.view_all",
                "deny",
                REASON,
                confirm_sensitive=True,
            )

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


class DatedExtraRoleTests(PermissionOverrideBase):
    def test_an_active_extra_role_applies_and_refreshes_immediately(self):
        role = self.make_role("Library desk", "library_desk", "library.borrow")
        self.assertFalse(user_has_code(self.lecturer, "library.borrow"))
        row = add_extra_role(self.admin, self.lecturer, role, REASON)
        # No manual cache clear: add_extra_role refreshes the edited account.
        self.assertTrue(user_has_code(self.lecturer, "library.borrow"))
        self.assertEqual(row.assigned_by, self.admin)
        self.assertEqual(row.reason, REASON)
        self.assertIn(role, self.lecturer.extra_roles.all())

    def test_a_future_dated_role_starts_later(self):
        role = self.make_role("Library desk", "library_desk", "library.borrow")
        starts = timezone.now() + timedelta(days=2)
        add_extra_role(
            self.admin,
            self.lecturer,
            role,
            REASON,
            starts_at=starts,
            expires_at=starts + timedelta(days=3),
        )
        self.assertFalse(user_has_code(self.lecturer, "library.borrow"))
        entry = extra_roles_for_account(self.lecturer)[0]
        self.assertEqual(entry["status"], "scheduled")
        self.assertFalse(entry["active"])
        self.assertEqual(extra_role_badge(entry), "Starts later")

        # Move the start into the past; the same account now holds the role.
        row = UserExtraRole.all_objects.get(user=self.lecturer, role=role)
        row.starts_at = timezone.now() - timedelta(minutes=1)
        row.save(update_fields=["starts_at"])
        clear_cached_codes(self.lecturer)
        self.assertTrue(user_has_code(self.lecturer, "library.borrow"))
        self.assertEqual(extra_roles_for_account(self.lecturer)[0]["status"], "active")

    def test_an_expired_role_stops_applying_and_is_kept_for_the_record(self):
        role = self.make_role("Library desk", "library_desk", "library.borrow")
        self.lecturer.extra_roles.add(role)
        row = UserExtraRole.all_objects.create(
            institution=self.inst,
            user=self.lecturer,
            role=role,
            reason=REASON,
            assigned_by=self.admin,
            starts_at=timezone.now() - timedelta(days=5),
            expires_at=timezone.now() - timedelta(days=1),
        )
        clear_cached_codes(self.lecturer)
        self.assertFalse(user_has_code(self.lecturer, "library.borrow"))
        entry = extra_roles_for_account(self.lecturer)[0]
        self.assertEqual(entry["status"], "expired")
        self.assertEqual(entry["assignment"], row)
        self.assertEqual(extra_role_badge(entry), "Expired")
        self.assertTrue(
            UserExtraRole.all_objects.filter(pk=row.pk).exists()
        )

    def test_a_legacy_extra_role_without_a_row_applies_indefinitely(self):
        role = self.make_role("Library desk", "library_desk", "library.borrow")
        self.lecturer.extra_roles.add(role)
        clear_cached_codes(self.lecturer)
        self.assertTrue(user_has_code(self.lecturer, "library.borrow"))
        entry = extra_roles_for_account(self.lecturer)[0]
        self.assertEqual(entry["status"], "indefinite")
        self.assertTrue(entry["active"])

    def test_removing_an_extra_role_stops_it_and_audits_it(self):
        role = self.make_role("Library desk", "library_desk", "library.borrow")
        add_extra_role(self.admin, self.lecturer, role, REASON)
        self.assertTrue(user_has_code(self.lecturer, "library.borrow"))
        remove_extra_role(self.admin, self.lecturer, role, REASON)
        self.assertFalse(user_has_code(self.lecturer, "library.borrow"))
        self.assertFalse(
            UserExtraRole.all_objects.filter(user=self.lecturer, role=role).exists()
        )
        self.assertTrue(
            AuditEntry.all_objects.filter(
                action="permission.extra_role_removed", object_id=str(self.lecturer.pk)
            ).exists()
        )


class RoleServiceTests(PermissionOverrideBase):
    def test_adding_a_role_is_audited_and_the_person_is_told(self):
        role = self.make_role("Library desk", "library_desk", "library.borrow")
        add_extra_role(self.admin, self.other_lecturer, role, REASON)
        entry = AuditEntry.all_objects.get(action="permission.extra_role_added")
        self.assertEqual(entry.actor, self.admin)
        self.assertEqual(entry.after["role"], "library_desk")
        self.assertEqual(entry.after["reason"], REASON)
        notice = Notification.objects.get(user=self.other_lecturer)
        self.assertEqual(notice.category, "permissions")
        self.assertIn("library_desk", notice.body)
        message = OutboundMessage.objects.get(recipient=self.other_lecturer.email)
        self.assertEqual(message.email_type, "permission_changed")
        self.assertIn("library_desk", message.body)

    def test_changing_a_main_role_touches_only_that_account(self):
        librarian = Role.objects.get(institution=self.inst, code="librarian")
        set_primary_role(
            self.admin,
            self.lecturer,
            librarian,
            REASON,
            confirm_sensitive=True,
        )
        self.lecturer.refresh_from_db()
        self.other_lecturer.refresh_from_db()
        self.assertEqual(self.lecturer.primary_role, librarian)
        self.assertIsNone(self.other_lecturer.primary_role)
        self.assertTrue(
            AuditEntry.all_objects.filter(
                action="permission.primary_role_changed",
                object_id=str(self.lecturer.pk),
            ).exists()
        )
        clear_cached_codes(self.lecturer)
        self.assertTrue(user_has_code(self.lecturer, "library.borrow"))

    def test_removing_all_extra_access_clears_roles_and_overrides(self):
        role = self.make_role("Library desk", "library_desk", "library.borrow")
        add_extra_role(self.admin, self.lecturer, role, REASON)
        set_override(self.admin, self.lecturer, "library.manage", "grant", REASON)
        removed = remove_all_extra_access(self.admin, self.lecturer, REASON)
        self.assertEqual(removed, {"roles": 1, "permissions": 1})
        self.assertFalse(self.lecturer.extra_roles.exists())
        self.assertFalse(
            UserPermissionOverride.all_objects.filter(user=self.lecturer).exists()
        )
        self.assertTrue(
            AuditEntry.all_objects.filter(
                action="permission.extra_access_removed",
                object_id=str(self.lecturer.pk),
            ).exists()
        )
        clear_cached_codes(self.lecturer)
        self.assertFalse(user_has_code(self.lecturer, "library.borrow"))

    def test_a_role_with_a_platform_permission_cannot_be_given(self):
        role = self.make_role("Platform reviewer", "platform_reviewer")
        RolePermission.objects.create(
            role=role,
            permission=Permission.objects.get(code="admin.create_institutions"),
        )
        with self.assertRaises(ValidationError):
            add_extra_role(self.admin, self.lecturer, role, REASON)
        self.assertNotIn(role, available_roles(self.admin, self.lecturer))

    def test_a_protected_role_needs_confirmation_an_expiry_and_a_long_reason(self):
        admin_role = Role.objects.get(institution=self.inst, code="institution_admin")
        expiry = timezone.now() + timedelta(days=30)
        with self.assertRaises(ValidationError):
            add_extra_role(self.admin, self.lecturer, admin_role, REASON)
        with self.assertRaises(ValidationError):
            add_extra_role(
                self.admin,
                self.lecturer,
                admin_role,
                REASON,
                confirm_sensitive=True,
            )
        with self.assertRaises(ValidationError):
            add_extra_role(
                self.admin,
                self.lecturer,
                admin_role,
                SHORT_REASON,
                confirm_sensitive=True,
                expires_at=expiry,
            )
        add_extra_role(
            self.admin,
            self.lecturer,
            admin_role,
            REASON,
            confirm_sensitive=True,
            expires_at=expiry,
            sod_ack="I understand",
        )
        self.assertTrue(user_has_code(self.lecturer, "admin.manage_roles"))
        self.assertTrue(user_has_code(self.lecturer, "finance.view_ledger"))

    def test_the_last_admin_cannot_lose_their_admin_rights(self):
        inst = Institution.objects.create(
            name="Solo School", slug="solo-role", type="secondary"
        )
        ensure_roles(inst)
        lecturer_role = Role.objects.get(institution=inst, code="lecturer")
        admin_role = Role.objects.get(institution=inst, code="institution_admin")
        actor = User.objects.create_user(
            "sleeping_admin_role", password="pw123456", role="admin",
            institution=inst, is_active=False,
        )
        primary_admin = User.objects.create_user(
            "primary_admin", password="pw123456", role="admin",
            institution=inst, primary_role=admin_role,
        )
        with self.assertRaises(ValidationError):
            set_primary_role(
                actor, primary_admin, lecturer_role, REASON, confirm_sensitive=True
            )

        primary_admin.is_active = False
        primary_admin.save(update_fields=["is_active"])
        extra_admin = User.objects.create_user(
            "extra_admin", password="pw123456", role="lecturer",
            institution=inst, primary_role=lecturer_role,
        )
        extra_admin.extra_roles.add(admin_role)
        with self.assertRaises(ValidationError):
            remove_extra_role(
                actor, extra_admin, admin_role, REASON, confirm_sensitive=True
            )

    def test_removing_all_extra_access_cannot_remove_the_last_admin(self):
        inst = Institution.objects.create(
            name="Solo Two School", slug="solo-role-two", type="secondary"
        )
        ensure_roles(inst)
        lecturer_role = Role.objects.get(institution=inst, code="lecturer")
        admin_role = Role.objects.get(institution=inst, code="institution_admin")
        actor = User.objects.create_user(
            "sleeping_admin_two", password="pw123456", role="admin",
            institution=inst, is_active=False,
        )
        target = User.objects.create_user(
            "last_extra_admin", password="pw123456", role="lecturer",
            institution=inst, primary_role=lecturer_role,
        )
        target.extra_roles.add(admin_role)
        with self.assertRaises(ValidationError):
            remove_all_extra_access(
                actor, target, REASON, confirm_sensitive=True
            )


class SegregationOfDutiesTests(PermissionOverrideBase):
    def test_a_risky_combination_needs_the_typed_acknowledgement(self):
        # A lecturer already enters marks; adding approval completes a risky pair.
        with self.assertRaises(ValidationError):
            validate_change(
                self.admin,
                self.lecturer,
                "academics.approve_results",
                "grant",
                REASON,
            )
        checked = validate_change(
            self.admin,
            self.lecturer,
            "academics.approve_results",
            "grant",
            REASON,
            sod_ack="I understand",
        )
        self.assertEqual(checked["sod_warnings"][0]["key"], "results_release")

    def test_an_institution_can_forbid_the_risky_combination(self):
        self.inst.settings = {
            **(self.inst.settings or {}),
            "forbid_segregation_of_duties": True,
        }
        self.inst.save(update_fields=["settings"])
        with self.assertRaises(ValidationError):
            validate_change(
                self.admin,
                self.other_lecturer,
                "academics.approve_results",
                "grant",
                REASON,
                sod_ack="I understand",
            )


class AccessPageActionTests(PermissionOverrideBase):
    def url_for(self, user):
        return reverse("user_permissions", args=[user.pk])

    def test_preview_add_and_remove_an_extra_role(self):
        self.login(self.admin)
        role = self.make_role("Library desk", "library_desk", "library.borrow")
        url = self.url_for(self.lecturer)

        preview = self.client.post(
            url, {"action": "preview_role", "role": role.pk, "reason": REASON}
        )
        self.assertEqual(preview.status_code, 200)
        self.assertContains(preview, "Preview: add a role")
        self.assertFalse(
            UserExtraRole.all_objects.filter(user=self.lecturer, role=role).exists()
        )

        added = self.client.post(
            url, {"action": "add_role", "role": role.pk, "reason": REASON}
        )
        self.assertRedirects(added, url)
        self.assertTrue(
            UserExtraRole.all_objects.filter(user=self.lecturer, role=role).exists()
        )
        self.assertContains(self.client.get(url), "Library desk")

        removed = self.client.post(
            url, {"action": "remove_role", "role": role.pk, "reason": REASON}
        )
        self.assertRedirects(removed, url)
        self.assertFalse(
            UserExtraRole.all_objects.filter(user=self.lecturer, role=role).exists()
        )

    def test_set_the_main_role_from_the_access_page(self):
        self.login(self.admin)
        registrar = Role.objects.get(institution=self.inst, code="registrar")
        resp = self.client.post(
            self.url_for(self.lecturer),
            {
                "action": "set_primary",
                "role": registrar.pk,
                "reason": REASON,
                "confirm_sensitive": "1",
            },
        )
        self.assertRedirects(resp, self.url_for(self.lecturer))
        self.lecturer.refresh_from_db()
        self.assertEqual(self.lecturer.primary_role, registrar)

    def test_remove_all_extra_access_from_the_access_page(self):
        self.login(self.admin)
        role = self.make_role("Library desk", "library_desk", "library.borrow")
        add_extra_role(self.admin, self.lecturer, role, REASON)
        set_override(self.admin, self.lecturer, "library.borrow", "grant", REASON)
        resp = self.client.post(
            self.url_for(self.lecturer),
            {"action": "remove_all", "reason": REASON},
        )
        self.assertRedirects(resp, self.url_for(self.lecturer))
        self.assertFalse(self.lecturer.extra_roles.exists())
        self.assertFalse(
            UserPermissionOverride.all_objects.filter(user=self.lecturer).exists()
        )

    def test_my_access_lists_the_extra_roles(self):
        role = self.make_role("Library desk", "library_desk", "library.borrow")
        add_extra_role(self.admin, self.lecturer, role, REASON)
        self.login(self.lecturer)
        resp = self.client.get(reverse("my_permissions"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "My additional roles")
        self.assertContains(resp, "Library desk")
        self.assertContains(resp, "library.borrow")

    def test_the_report_and_exports_include_extra_roles(self):
        role = self.make_role("Library desk", "library_desk", "library.borrow")
        add_extra_role(
            self.admin,
            self.lecturer,
            role,
            REASON,
            expires_at=timezone.now() + timedelta(days=10),
        )
        self.login(self.admin)
        report = self.client.get(reverse("permission_report"))
        self.assertContains(report, "People with extra access")
        self.assertContains(report, "lec@example.com")
        self.assertContains(report, "library_desk")
        self.assertEqual(
            list(
                soon_expiring_extra_roles(self.inst).values_list(
                    "role__code", flat=True
                )
            ),
            ["library_desk"],
        )
        csv_resp = self.client.get(
            reverse("permission_report_export", args=["csv"])
        )
        self.assertIn(b"library_desk", csv_resp.content)
        xlsx_resp = self.client.get(
            reverse("permission_report_export", args=["xlsx"])
        )
        self.assertTrue(xlsx_resp.content.startswith(b"PK"))

    def test_expiry_reminders_are_sent_once(self):
        cache.clear()
        role = self.make_role("Library desk", "library_desk", "library.borrow")
        add_extra_role(
            self.admin,
            self.other_lecturer,
            role,
            REASON,
            expires_at=timezone.now() + timedelta(days=2),
        )
        Notification.objects.filter(user=self.other_lecturer).delete()
        OutboundMessage.objects.all().delete()

        self.assertEqual(send_expiry_reminders(institution=self.inst), 1)
        self.assertTrue(
            Notification.objects.filter(user=self.other_lecturer).exists()
        )
        self.assertTrue(
            OutboundMessage.objects.filter(
                recipient=self.other_lecturer.email,
                email_type="permission_changed",
            ).exists()
        )
        # The cache guard stops a daily job sending the same reminder twice.
        self.assertEqual(send_expiry_reminders(institution=self.inst), 0)


class RoleTenantIsolationTests(PermissionOverrideBase):
    def test_roles_never_cross_institutions(self):
        foreign_role = self.make_role(
            "Other library desk",
            "other_library_desk",
            "library.borrow",
            institution=self.other_inst,
        )
        other_admin = User.objects.create_user(
            "other_admin", password="pw123456", role="admin",
            institution=self.other_inst,
        )
        # An Alpha administrator can neither see nor give a Beta role.
        self.assertEqual(available_roles(self.admin, self.foreign), [])
        with self.assertRaises(ValidationError):
            add_extra_role(self.admin, self.lecturer, foreign_role, REASON)
        with self.assertRaises(ValidationError):
            add_extra_role(self.admin, self.foreign, foreign_role, REASON)

        # A Beta role held in Beta never appears in Alpha's report.
        add_extra_role(other_admin, self.foreign, foreign_role, REASON)
        self.assertEqual(custom_permission_report(self.inst), [])
        other_rows = custom_permission_report(self.other_inst)
        self.assertEqual(len(other_rows), 1)
        self.assertEqual(other_rows[0]["user"], self.foreign)
        self.assertEqual(
            [entry["role"] for entry in other_rows[0]["extra_roles"]],
            [foreign_role],
        )


class AccessLayoutContractTests(SimpleTestCase):
    def read_text(self, relative):
        return (Path(django_settings.BASE_DIR) / relative).read_text(encoding="utf-8")

    def test_the_access_editor_has_the_required_controls_and_sections(self):
        template = self.read_text("templates/core/user_permissions.html")
        for needle in (
            "access-identity",
            "access-role-chips",
            "access-grid",
            "Additional roles",
            "data-role-search",
            "data-role-option",
            'name="starts_at"',
            'name="expires_at"',
            "Segregation-of-duties acknowledgement",
            'value="reset"',
            'value="remove_all"',
            "data-permission-search",
            "data-permission-custom-only",
        ):
            self.assertIn(needle, template)

    def test_the_supporting_screens_use_the_new_names(self):
        my_access = self.read_text("templates/core/my_permissions.html")
        report = self.read_text("templates/core/permission_report.html")
        self.assertIn("My additional roles", my_access)
        self.assertIn("My access", my_access)
        self.assertIn("People with extra access", report)
        self.assertIn("Extra role expiries", self.read_text("core/views.py"))

    def test_the_styles_and_scripts_cover_the_access_layout(self):
        css = self.read_text("static/css/components.css")
        for selector in (
            ".access-grid",
            ".access-role-chips",
            ".extra-role-item",
            ".role-option",
            ".sticky-actions",
        ):
            self.assertIn(selector, css)
        # The Save bar is sticky, so the form reserves space for it.
        self.assertIn("padding-bottom: calc(var(--sticky-bar-h)", css)
        self.assertIn("@media (max-width: 760px)", css)
        self.assertIn(".extra-role-item", css)
        script = self.read_text("static/js/permissions.js")
        self.assertIn("data-role-search", script)
        self.assertIn("setUpRoleFilter", script)
