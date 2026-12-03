from django.urls import reverse

from platform_admin.models import Plan, Subscription

from .base import PlatformTestBase


class ReproPlanChecklistTests(PlatformTestBase):
    def test_assigning_a_plan_ticks_the_checklist(self):
        self.login(self.main)
        response = self.client.post(
            reverse("platform_admin:institution_create"),
            {
                "name": "Plan College",
                "slug": "plan-college",
                "type": "secondary",
                "contact_email": "office@plan.example",
                "contact_phone": "+263771111111",
                "address": "12 Main Road, Harare",
                "website": "",
                "access_grant_max_hours": 24,
                "public_page_enabled": "on",
            },
        )
        print("create", response.status_code, response.get("Location"))
        from core.models import Institution

        institution = Institution.objects.get(slug="plan-college")

        response = self.client.post(
            reverse("platform_admin:plans"),
            {
                "code": "repro-plan",
                "name": "Repro Plan",
                "description": "",
                "monthly_price": "10.00",
                "annual_price": "100.00",
                "currency": "USD",
                "trial_days": 14,
                "max_students": 100,
                "max_staff": 10,
                "modules": [],
                "is_active": "on",
                "ordering": 0,
            },
        )
        print("plan", response.status_code, response.get("Location"))
        plan = Plan.objects.get(code="repro-plan")

        response = self.client.post(
            reverse("platform_admin:subscriptions"),
            {
                "institution": institution.pk,
                "plan": plan.pk,
                "status": Subscription.Status.TRIALING,
                "billing_cycle": Subscription.Cycle.MONTHLY,
                "current_period_start": "",
                "trial_ends_at": "",
            },
        )
        print("sub", response.status_code, response.get("Location"))
        print("subs", list(Subscription.objects.values()))
        page = self.client.get(
            reverse("platform_admin:institution_admins", args=[institution.pk])
        )
        print("page", page.status_code)
        print(page.context["checklist"])
        item = next(i for i in page.context["checklist"]["items"] if i["key"] == "plan")
        self.assertTrue(item["done"], item)
