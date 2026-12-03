"""Migration 0009 must repair production duplicates before adding the constraint.

These tests run the real migration executor backwards to 0008, insert data that
the old schema allows, then migrate forwards. They run on whatever database the
suite is configured with; the last test is the same scenario explicitly marked
for PostgreSQL when a PostgreSQL DATABASE_URL is supplied.
"""

from __future__ import annotations

import importlib
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from platform_admin.models import PlatformAuditLog

MIGRATION_0009 = importlib.import_module(
    "platform_admin.migrations.0009_subscription_billing_day_subscription_start_date_and_more"
)
BEFORE = ("platform_admin", "0008_alter_platformrequest_kind")
AFTER = ("platform_admin", "0009_subscription_billing_day_subscription_start_date_and_more")
AUDIT_ACTION = MIGRATION_0009.AUDIT_ACTION
NOTE = MIGRATION_0009.NOTE


def state_nodes(platform_node, leaves):
    """Full project state with one chosen platform_admin node and all other apps."""
    return [platform_node] + [node for node in leaves if node[0] != "platform_admin"]


@contextmanager
def legacy_schema():
    """Yield (old apps, migrate-forward callback) and always restore the schema."""
    executor = MigrationExecutor(connection)
    leaves = executor.loader.graph.leaf_nodes()
    executor.migrate([BEFORE])
    old_apps = executor.loader.project_state(
        state_nodes(BEFORE, leaves)
    ).apps

    def forward():
        mover = MigrationExecutor(connection)
        mover.migrate([AFTER])
        return mover.loader.project_state(state_nodes(AFTER, leaves)).apps

    try:
        yield old_apps, forward
    finally:
        MigrationExecutor(connection).migrate(leaves)


def make_institution(apps, name, slug):
    Institution = apps.get_model("core", "Institution")
    return Institution.objects.create(name=name, slug=slug, type="college")


def make_plan(apps, code):
    Plan = apps.get_model("platform_admin", "Plan")
    return Plan.objects.create(code=code, name=code.title(), trial_days=14)


def make_subscription(apps, institution, plan, status, *, days_old=0):
    Subscription = apps.get_model("platform_admin", "Subscription")
    subscription = Subscription.objects.create(
        institution=institution,
        plan=plan,
        status=status,
    )
    Subscription.objects.filter(pk=subscription.pk).update(
        updated=timezone.now() - timedelta(days=days_old)
    )
    return subscription


def add_invoice_with_payment(apps, institution, subscription, number):
    Invoice = apps.get_model("platform_admin", "PlatformInvoice")
    Payment = apps.get_model("platform_admin", "PlatformPayment")
    invoice = Invoice.objects.create(
        institution=institution,
        subscription=subscription,
        number=number,
        amount=Decimal("25.00"),
    )
    Payment.objects.create(invoice=invoice, amount=Decimal("25.00"))
    return invoice


def settings_at(apps, target):
    return apps.get_model("platform_admin", target)


def resolve_with_duplicates():
    """Create the production-shaped data and migrate; return ids for assertions."""
    with legacy_schema() as (old_apps, forward):
        plan = make_plan(old_apps, "migration-test-plan")
        institution_two = make_institution(old_apps, "Two Plans College", "two-plans-college")
        institution_past_due = make_institution(old_apps, "Past Due College", "past-due-college")
        institution_clean = make_institution(old_apps, "Clean College", "clean-college")

        # Institution 1: an older active row with an invoice/payment, the most
        # recently updated trial row (the one to keep), and a past-due row.
        old_active = make_subscription(
            old_apps, institution_two, plan, "active", days_old=5
        )
        newest_trial = make_subscription(
            old_apps, institution_two, plan, "trialing", days_old=0
        )
        past_due = make_subscription(
            old_apps, institution_two, plan, "past_due", days_old=1
        )
        invoice = add_invoice_with_payment(
            old_apps, institution_two, old_active, "MIG-0009-INV-1"
        )

        # Institution 2: no active/trial row, so the newest id must win.
        older_past_due = make_subscription(
            old_apps, institution_past_due, plan, "past_due", days_old=3
        )
        newer_past_due = make_subscription(
            old_apps, institution_past_due, plan, "past_due", days_old=0
        )

        clean_subscription = make_subscription(
            old_apps, institution_clean, plan, "active", days_old=0
        )
        old_apps.get_model("platform_admin", "Subscription").objects.create(
            institution=institution_clean,
            plan=plan,
            status="cancelled",
            notes="historic cancellation",
        )

        ids_before = {
            "old_active": old_active.pk,
            "newest_trial": newest_trial.pk,
            "past_due": past_due.pk,
            "older_past_due": older_past_due.pk,
            "newer_past_due": newer_past_due.pk,
            "clean": clean_subscription.pk,
            "invoice": invoice.pk,
        }
        new_apps = forward()
        return new_apps, ids_before


@pytest.mark.django_db(transaction=True)
def test_migration_keeps_one_current_plan_per_institution_without_deleting_history():
    new_apps, ids = resolve_with_duplicates()
    Subscription = settings_at(new_apps, "Subscription")
    AuditLog = settings_at(new_apps, "PlatformAuditLog")
    Invoice = settings_at(new_apps, "PlatformInvoice")

    kept_two = Subscription.objects.get(pk=ids["newest_trial"])
    assert kept_two.status == "trialing"
    assert Subscription.objects.get(pk=ids["old_active"]).status == "cancelled"
    assert Subscription.objects.get(pk=ids["past_due"]).status == "cancelled"
    assert Subscription.objects.get(pk=ids["newer_past_due"]).status == "past_due"
    assert Subscription.objects.get(pk=ids["older_past_due"]).status == "cancelled"
    assert Subscription.objects.get(pk=ids["clean"]).status == "active"

    for changed_id in (ids["old_active"], ids["past_due"], ids["older_past_due"]):
        row = Subscription.objects.get(pk=changed_id)
        assert NOTE in row.notes
        assert row.current_period_end is not None

    # The invoice and its payment survive, still pointing at the closed row.
    invoice = Invoice.objects.get(pk=ids["invoice"])
    assert invoice.subscription_id == ids["old_active"]
    assert invoice.payments.count() == 1

    entries = list(AuditLog.objects.filter(action=AUDIT_ACTION).order_by("pk"))
    assert len(entries) == 2
    by_institution = {entry.institution_id: entry.detail for entry in entries}
    institution_two = Subscription.objects.get(pk=ids["newest_trial"]).institution_id
    past_due_institution = Subscription.objects.get(pk=ids["newer_past_due"]).institution_id
    assert by_institution[institution_two]["kept_id"] == ids["newest_trial"]
    assert set(by_institution[institution_two]["changed_ids"]) == {
        ids["old_active"],
        ids["past_due"],
    }
    assert by_institution[past_due_institution]["kept_id"] == ids["newer_past_due"]
    assert by_institution[past_due_institution]["changed_ids"] == [ids["older_past_due"]]

    # The real audit model can still verify the hash chain written by the
    # historical model in the migration.
    assert PlatformAuditLog.verify_chain() is True


@pytest.mark.django_db(transaction=True)
def test_migration_cleanup_is_idempotent_and_reversible():
    new_apps, ids = resolve_with_duplicates()
    Subscription = settings_at(new_apps, "Subscription")
    AuditLog = settings_at(new_apps, "PlatformAuditLog")
    assert AuditLog.objects.filter(action=AUDIT_ACTION).count() == 2

    # Calling the data step again must not change anything or add audit rows.
    MIGRATION_0009.resolve_duplicate_subscriptions(new_apps, None)
    assert AuditLog.objects.filter(action=AUDIT_ACTION).count() == 2
    assert Subscription.objects.get(pk=ids["old_active"]).status == "cancelled"

    executor = MigrationExecutor(connection)
    leaves = executor.loader.graph.leaf_nodes()
    try:
        executor.migrate([BEFORE])
        old_apps = executor.loader.project_state(state_nodes(BEFORE, leaves)).apps
        restored = old_apps.get_model("platform_admin", "Subscription")
        for pk in (ids["old_active"], ids["past_due"], ids["older_past_due"]):
            assert restored.objects.get(pk=pk).status in ("active", "trialing", "past_due")
            assert NOTE not in restored.objects.get(pk=pk).notes
    finally:
        MigrationExecutor(connection).migrate(leaves)


@pytest.mark.django_db(transaction=True)
def test_migration_with_no_duplicates_leaves_everything_alone():
    with legacy_schema() as (old_apps, forward):
        plan = make_plan(old_apps, "clean-only-plan")
        institution = make_institution(old_apps, "Only One College", "only-one-college")
        subscription = make_subscription(old_apps, institution, plan, "trialing")
        original_notes = subscription.notes

        new_apps = forward()
        Subscription = settings_at(new_apps, "Subscription")
        AuditLog = settings_at(new_apps, "PlatformAuditLog")
        row = Subscription.objects.get(pk=subscription.pk)
        assert row.status == "trialing"
        assert row.notes == original_notes
        assert row.current_period_end is None
        assert AuditLog.objects.filter(action=AUDIT_ACTION).count() == 0


@pytest.mark.skipif(
    connection.vendor != "postgresql",
    reason="PostgreSQL is not configured; set DATABASE_URL to run this case there",
)
@pytest.mark.django_db(transaction=True)
def test_migration_on_postgresql_with_duplicates_and_invoices():
    new_apps, ids = resolve_with_duplicates()
    assert connection.vendor == "postgresql"
    Subscription = settings_at(new_apps, "Subscription")
    assert Subscription.objects.get(pk=ids["old_active"]).status == "cancelled"
    assert Subscription.objects.get(pk=ids["newest_trial"]).status == "trialing"
    assert Subscription.objects.filter(status__in=MIGRATION_0009.CURRENT_STATUSES).count() == 3
