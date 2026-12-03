"""Regression coverage for the institution onboarding checklist.

The bug this file pins down: assigning a plan on the platform subscriptions
screen used to leave "Plan assigned" unticked on the onboarding page. The page
and the assign form now read the same uncached predicate, and the form keeps
exactly one current subscription for the institution it was opened for.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from academics.models import AcademicYear
from core.models import Institution, InstitutionModule
from platform_admin.models import InstitutionOnboarding, Subscription
from platform_admin.onboarding import (
    admin_checklist,
    institution_admin_signed_in,
    institution_has_academic_year,
    institution_has_administrator,
    institution_has_first_users,
    institution_has_logo,
    institution_has_modules,
    institution_has_plan,
    mark_admin_signed_in,
)

from .base import PlatformTestBase


class PlanChecklistRegressionTests(PlatformTestBase):
    def new_institution(self, name="Checklist College", slug="checklist-college"):
        self.login(self.main)
        response = self.client.post(
            reverse("platform_admin:institution_create"),
            {
                "name": name,
                "slug": slug,
                "type": "college",
                "contact_email": "office@checklist.example",
                "contact_phone": "+263771111111",
                "address": "1 Main Road, Harare",
                "website": "",
                "access_grant_max_hours": 24,
                "public_page_enabled": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        return Institution.objects.get(slug=slug)

    def checklist_page(self, institution):
        page = self.client.get(
            reverse("platform_admin:institution_admins", args=[institution.pk])
        )
        self.assertEqual(page.status_code, 200)
        items = {item["key"]: item for item in page.context["checklist"]["items"]}
        return page, items

    def assign_payload(self, institution_obj, plan, **overrides):
        data = {
            "institution": institution_obj.pk,
            "plan": plan.pk,
            "status": Subscription.Status.TRIALING,
            "billing_cycle": Subscription.Cycle.MONTHLY,
            "start_date": "",
            "billing_day": "",
            "trial_ends_at": "",
        }
        data.update(overrides)
        return data

    def test_assigning_a_plan_ticks_the_checklist_after_a_page_reload(self):
        institution = self.new_institution()
        _, before = self.checklist_page(institution)
        self.assertFalse(before["plan"]["done"])

        response = self.client.post(
            reverse("platform_admin:subscriptions"),
            self.assign_payload(institution, self.plans["starter"]),
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f"Plan assigned for {institution.name}")
        self.assertTrue(Subscription.objects.filter(institution=institution).exists())

        _, after = self.checklist_page(institution)
        self.assertTrue(after["plan"]["done"], after["plan"])
        self.assertNotIn("Plan assigned", after["plan"]["detail"])
        self.assertEqual(
            admin_checklist(institution)["missing"],
            [item["label"] for item in admin_checklist(institution)["items"] if not item["done"]],
        )

    def test_do_this_link_targets_this_institutions_assign_form(self):
        institution = self.new_institution()
        _, items = self.checklist_page(institution)
        self.assertEqual(
            items["plan"]["url"],
            f"{reverse('platform_admin:subscriptions')}?institution={institution.pk}",
        )

        response = self.client.get(items["plan"]["url"])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["form"].initial["institution"], institution.pk)
        self.assertContains(response, f'value="{institution.pk}" selected')
        self.assertContains(response, f"Assigning for <strong>{institution.name}</strong>")

    def test_form_creates_then_updates_one_current_subscription(self):
        institution = self.new_institution()
        url = reverse("platform_admin:subscriptions")
        response = self.client.post(
            url,
            self.assign_payload(
                institution,
                self.plans["starter"],
                status=Subscription.Status.ACTIVE,
                start_date="2026-12-07",
            ),
        )
        self.assertEqual(response.status_code, 302)
        subscription = Subscription.objects.get(institution=institution)
        self.assertEqual(subscription.status, Subscription.Status.ACTIVE)
        self.assertEqual(subscription.start_date, date(2026, 12, 7))
        self.assertEqual(subscription.billing_day, 7)
        self.assertIsNone(subscription.trial_ends_at)
        self.assertEqual(timezone.localtime(subscription.current_period_start).date(), date(2026, 12, 7))
        self.assertEqual(timezone.localtime(subscription.current_period_end).date(), date(2027, 1, 7))

        response = self.client.post(
            url,
            self.assign_payload(institution, self.plans["standard"]),
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Subscription.objects.filter(institution=institution).count(), 1)
        subscription.refresh_from_db()
        self.assertEqual(subscription.plan, self.plans["standard"])
        self.assertEqual(subscription.status, Subscription.Status.TRIALING)
        self.assertIsNotNone(subscription.trial_ends_at)
        self.assertTrue(institution_has_plan(institution))

    def test_defaults_come_from_today_and_the_plan_trial_period(self):
        institution = self.new_institution()
        response = self.client.post(
            reverse("platform_admin:subscriptions"),
            self.assign_payload(institution, self.plans["starter"]),
        )
        self.assertEqual(response.status_code, 302)
        subscription = Subscription.objects.get(institution=institution)
        today = timezone.localdate()
        self.assertEqual(subscription.start_date, today)
        self.assertEqual(subscription.billing_day, today.day)
        self.assertIsNotNone(subscription.trial_ends_at)
        self.assertAlmostEqual(
            subscription.trial_ends_at - timezone.make_aware(
                datetime.combine(today, time.min)
            ),
            timedelta(days=self.plans["starter"].trial_days),
            delta=timedelta(seconds=1),
        )

    def test_another_institutions_plan_does_not_tick_this_checklist(self):
        institution = self.new_institution()
        Subscription.objects.create(
            institution=self.other,
            plan=self.plans["starter"],
            status=Subscription.Status.ACTIVE,
        )
        self.assertFalse(institution_has_plan(institution))
        _, items = self.checklist_page(institution)
        self.assertFalse(items["plan"]["done"])

    def test_cancelled_plan_does_not_tick_the_checklist(self):
        institution = self.new_institution()
        Subscription.objects.create(
            institution=institution,
            plan=self.plans["starter"],
            status=Subscription.Status.CANCELLED,
        )
        self.assertFalse(institution_has_plan(institution))
        _, items = self.checklist_page(institution)
        self.assertFalse(items["plan"]["done"])

    def test_checklist_is_read_fresh_on_every_request(self):
        institution = self.new_institution()
        self.assertFalse(institution_has_plan(institution))
        Subscription.objects.create(
            institution=institution, plan=self.plans["starter"], status=Subscription.Status.ACTIVE
        )
        self.assertTrue(institution_has_plan(institution))
        _, items = self.checklist_page(institution)
        self.assertTrue(items["plan"]["done"])

    def test_validation_errors_are_visible_and_nothing_is_saved(self):
        institution = self.new_institution()
        url = reverse("platform_admin:subscriptions")
        response = self.client.post(
            url,
            self.assign_payload(institution, self.plans["starter"], status="draft"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["status"])
        self.assertContains(response, "correct the errors below")
        self.assertFalse(Subscription.objects.filter(institution=institution).exists())

        response = self.client.post(
            url, self.assign_payload(institution, self.plans["starter"], institution="")
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["institution"])
        self.assertFalse(Subscription.objects.filter(institution=institution).exists())

    def test_a_current_plan_is_never_replaced_by_two_competing_rows(self):
        institution = self.new_institution()
        Subscription.objects.create(
            institution=institution,
            plan=self.plans["starter"],
            status=Subscription.Status.CANCELLED,
        )
        response = self.client.post(
            reverse("platform_admin:subscriptions"),
            self.assign_payload(institution, self.plans["standard"]),
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            Subscription.objects.filter(institution=institution, status=Subscription.Status.ACTIVE)
            .count(),
            0,
        )
        self.assertEqual(
            Subscription.objects.filter(
                institution=institution, status=Subscription.Status.TRIALING
            ).count(),
            1,
        )
        self.assertEqual(Subscription.objects.filter(institution=institution).count(), 2)

    def test_no_plans_page_says_so_and_links_to_plans(self):
        institution = self.new_institution()
        from platform_admin.models import Plan

        Plan.objects.all().delete()
        page, items = self.checklist_page(institution)
        self.assertFalse(page.context["checklist"]["has_plans"])
        self.assertEqual(items["plan"]["url"], reverse("platform_admin:plans"))
        self.assertContains(page, "No plans exist yet")
        self.assertContains(page, reverse("platform_admin:plans"))


class ChecklistItemPredicateTests(PlatformTestBase):
    def new_institution(self, name="Predicate College", slug="predicate-college"):
        self.login(self.main)
        response = self.client.post(
            reverse("platform_admin:institution_create"),
            {
                "name": name,
                "slug": slug,
                "type": "college",
                "access_grant_max_hours": 24,
            },
        )
        self.assertEqual(response.status_code, 302)
        return Institution.objects.get(slug=slug)

    def item(self, institution, key):
        return next(item for item in admin_checklist(institution)["items"] if item["key"] == key)

    def test_administrator_created_item(self):
        institution = self.new_institution()
        self.assertFalse(institution_has_administrator(institution))
        self.assertFalse(self.item(institution, "administrator")["done"])
        from platform_admin.onboarding import add_administrator

        add_administrator(
            institution,
            full_name="Predicate Admin",
            email="predicate.admin@example.com",
            access_mode="temporary_password",
            actor=self.main,
        )
        self.assertTrue(institution_has_administrator(institution))
        self.assertTrue(self.item(institution, "administrator")["done"])
        self.assertEqual(
            InstitutionOnboarding.objects.get(institution=institution).first_admin_created_at.date(),
            timezone.localdate(),
        )

    def test_administrator_signed_in_item(self):
        institution = self.new_institution()
        from platform_admin.onboarding import add_administrator

        admin = add_administrator(
            institution,
            full_name="Signed In Admin",
            email="signed.in@example.com",
            access_mode="temporary_password",
            actor=self.main,
        ).user
        self.assertFalse(institution_admin_signed_in(institution))
        self.assertFalse(self.item(institution, "signed_in")["done"])
        mark_admin_signed_in(admin)
        self.assertTrue(institution_admin_signed_in(institution))
        self.assertTrue(self.item(institution, "signed_in")["done"])

    def test_logo_uploaded_item(self):
        institution = self.new_institution()
        self.assertFalse(institution_has_logo(institution))
        institution.settings = {"logo": "institutions/logo.png"}
        institution.save(update_fields=["settings"])
        self.assertTrue(institution_has_logo(institution))
        self.assertTrue(self.item(institution, "logo")["done"])

    def test_academic_year_set_up_item(self):
        institution = self.new_institution()
        self.assertFalse(institution_has_academic_year(institution))
        AcademicYear.all_objects.create(
            institution=institution,
            name="2026",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )
        self.assertTrue(institution_has_academic_year(institution))
        self.assertTrue(self.item(institution, "academic_year")["done"])

    def test_modules_chosen_item(self):
        institution = self.new_institution()
        InstitutionModule.objects.filter(institution=institution).update(enabled=False)
        self.assertFalse(institution_has_modules(institution))
        self.assertFalse(self.item(institution, "modules")["done"])
        row = InstitutionModule.objects.filter(institution=institution).first()
        row.enabled = True
        row.save(update_fields=["enabled"])
        self.assertTrue(institution_has_modules(institution))
        self.assertTrue(self.item(institution, "modules")["done"])

    def test_first_users_added_item(self):
        institution = self.new_institution()
        self.assertFalse(institution_has_first_users(institution))
        get_user_model().objects.create_user(
            "predicate.student",
            email="predicate.student@example.com",
            role="student",
            institution=institution,
            password="Str0ngPass!2026",
        )
        self.assertTrue(institution_has_first_users(institution))
        self.assertTrue(self.item(institution, "first_users")["done"])

    def test_plan_assigned_item(self):
        institution = self.new_institution()
        self.assertFalse(institution_has_plan(institution))
        Subscription.objects.create(
            institution=institution,
            plan=self.plans["starter"],
            status=Subscription.Status.ACTIVE,
        )
        self.assertTrue(institution_has_plan(institution))
        self.assertTrue(self.item(institution, "plan")["done"])
