"""The assign-plan service must keep exactly one current subscription."""

from __future__ import annotations

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.models import Institution
from platform_admin.models import Plan, Subscription
from platform_admin.services import CURRENT_SUBSCRIPTION_STATUSES, assign_subscription


@pytest.fixture
def institution():
    return Institution.objects.create(name="Assign Service College", slug="assign-service-college")


@pytest.fixture
def plans():
    first = Plan.objects.create(code="service-starter", name="Starter")
    second = Plan.objects.create(code="service-standard", name="Standard")
    return first, second


def subscription(institution, plan, status, notes=""):
    return Subscription.objects.create(
        institution=institution,
        plan=plan,
        status=status,
        start_date=timezone.localdate(),
        billing_day=1,
        notes=notes,
    )


@pytest.mark.django_db
def test_assignment_ends_the_old_plan_and_updates_the_new_one(institution, plans):
    starter, standard = plans
    old = subscription(institution, starter, "active", notes="signed up in person")
    proposal = Subscription(
        institution=institution,
        plan=standard,
        status="trialing",
        start_date=timezone.localdate(),
        billing_day=1,
    )

    with transaction.atomic():
        kept = assign_subscription(proposal)

    assert kept.pk == old.pk
    assert kept.plan == standard
    assert kept.status == "trialing"
    old.refresh_from_db()
    assert old.status == "trialing"
    assert Subscription.objects.filter(
        institution=institution, status__in=CURRENT_SUBSCRIPTION_STATUSES
    ).count() == 1
    assert Subscription.objects.filter(institution=institution).count() == 1


@pytest.mark.django_db
def test_assignment_creates_a_current_row_when_only_history_exists(institution, plans):
    starter, standard = plans
    old = subscription(institution, starter, "cancelled", notes="old invoice")
    kept = assign_subscription(
        Subscription(
            institution=institution,
            plan=standard,
            status="trialing",
            start_date=timezone.localdate(),
            billing_day=1,
        )
    )

    assert kept.pk != old.pk
    old.refresh_from_db()
    assert old.status == "cancelled"
    assert old.notes == "old invoice"
    assert Subscription.objects.filter(institution=institution).count() == 2
    assert Subscription.objects.filter(
        institution=institution, status__in=CURRENT_SUBSCRIPTION_STATUSES
    ).count() == 1


@pytest.mark.django_db
def test_invalid_assignment_rolls_back_and_keeps_the_current_plan(institution, plans):
    starter, standard = plans
    current = subscription(institution, starter, "active")

    with pytest.raises(ValueError):
        with transaction.atomic():
            assign_subscription(
                Subscription(institution=institution, plan=standard, status="active")
            )
            raise ValueError("simulate a failure elsewhere in the request")

    current.refresh_from_db()
    assert current.status == "active"
    assert Subscription.objects.filter(institution=institution).count() == 1


@pytest.mark.django_db
def test_database_rejects_a_second_current_subscription(institution, plans):
    starter, _ = plans
    subscription(institution, starter, "active")
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            subscription(institution, starter, "trialing")
