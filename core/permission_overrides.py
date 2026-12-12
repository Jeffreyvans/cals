"""Per-account permission overrides: the rules behind the screens.

A role gives a baseline. An individual override then adds one permission
(:class:`~core.models.UserPermissionOverride.Effect.GRANT`) or removes one
(``DENY``) for a single account. A block always wins, an expired row is
ignored, and nothing ever follows a person into another institution.

This module owns the business rules, not the HTML: validation, the safeguards
(no self-editing, no escalation, no platform permissions, last-admin
protection, protected categories), audit rows, notifications and the report.
The views are thin wrappers around these functions so a management command or
a future API can use exactly the same rules.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from accounts.user_admin import (
    is_institution_admin,
    legacy_role_for,
    role_code_for,
)
from core.access import (
    active_extra_role_ids,
    extra_role_assignments_for,
    permission_codes_for,
    permission_codes_snapshot,
    role_permission_sources,
    user_has_code,
)
from core.audit import log_action
from core.email_types import PERMISSION_CHANGED
from core.models import Permission, Role, UserExtraRole, UserPermissionOverride
from core.notifications import absolute_url, notify, sanitize_detail, send_email
from core.permissions import PERMISSIONS
from core.roles import PLATFORM_ONLY

MIN_REASON = 10
PROTECTED_MIN_REASON = 20
SOON_EXPIRING_DAYS = 30

AREA_ORDER = [
    "Students",
    "Academics",
    "Finance",
    "Results",
    "Admissions",
    "Library",
    "Health",
    "Counselling",
    "HR and payroll",
    "Users and roles",
    "Reports",
    "Settings and others",
]

RESULT_CODES = {
    "academics.enter_marks",
    "academics.moderate_marks",
    "academics.approve_results",
    "academics.release_results",
    "academics.view_reports",
}

USER_ROLE_CODES = {
    "admin.manage_users",
    "admin.manage_roles",
    "admin.manage_permissions",
}

HEALTH_CODES = {
    "students.view_health",
    "health.view_records",
    "health.view_safe_alerts",
    "health.manage",
}

COUNSELLING_CODES = {
    "students.view_counselling",
    "counselling.view_notes",
    "counselling.view_all_notes",
    "counselling.manage",
}

# These categories carry a higher duty of care. Changing them needs an extra
# confirmation, a longer reason and an optional expiry date.
PROTECTED_CODES = (
    HEALTH_CODES
    | COUNSELLING_CODES
    | {
        "students.view_all",
        "payroll.manage",
        "payroll.approve",
        "hr.manage",
        "student_affairs.manage",
        "admin.manage_permissions",
        "admin.manage_roles",
        "admin.manage_users",
        "admin.view_audit",
        "finance.view_ledger",
    }
)

CRITICAL_ADMIN_CODES = {
    "admin.manage_permissions",
    "admin.manage_roles",
    "admin.manage_users",
}

SOD_ACK_MIN = 5

# Combinations that put too much power in one pair of hands. The third rule
# uses the finance example from the access-review requirements.
SEGREGATION_RULES = (
    {
        "key": "finance_collection",
        "label": "Create invoices, receive payments and approve refunds",
        "codes": {
            "finance.issue_invoice",
            "finance.receive_payment",
            "finance.approve_refund",
        },
        "description": (
            "One person could create an invoice, take the payment and approve "
            "the refund without a second pair of eyes."
        ),
    },
    {
        "key": "payroll_run",
        "label": "Prepare and approve payroll",
        "codes": {"payroll.manage", "payroll.approve"},
        "description": (
            "One person could prepare a payroll run and approve it themselves."
        ),
    },
    {
        "key": "results_release",
        "label": "Enter and approve results",
        "codes": {"academics.enter_marks", "academics.approve_results"},
        "description": (
            "One person could enter marks and approve the same results."
        ),
    },
)

_ADMIN_PREFIXES = {"admin", "notices", "search", "messages", "ai", "errors"}
_ACADEMIC_PREFIXES = {
    "academics",
    "exams",
    "lms",
    "research",
    "labs",
    "sports",
    "careers",
    "boarding",
    "transport",
    "catering",
}
_FINANCE_PREFIXES = {"finance", "procurement", "fiscalisation"}


def area_for(code):
    """The heading a permission sits under on the account screens."""
    if code in HEALTH_CODES:
        return "Health"
    if code in COUNSELLING_CODES:
        return "Counselling"
    if code in RESULT_CODES:
        return "Results"
    if code in USER_ROLE_CODES:
        return "Users and roles"
    prefix = code.split(".", 1)[0]
    if prefix == "students":
        return "Students"
    if prefix in _ACADEMIC_PREFIXES:
        return "Academics"
    if prefix in _FINANCE_PREFIXES:
        return "Finance"
    if prefix == "admissions":
        return "Admissions"
    if prefix == "library":
        return "Library"
    if prefix in {"hr", "payroll"}:
        return "HR and payroll"
    if prefix == "reports":
        return "Reports"
    return "Settings and others"


def is_protected(code):
    return code in PROTECTED_CODES


def segregation_warnings_for_codes(codes):
    """Return the risky combinations fully present in ``codes``."""
    codes = set(codes or ())
    return [
        rule for rule in SEGREGATION_RULES if rule["codes"] <= codes
    ]


def new_segregation_warnings(before_codes, after_codes):
    """Only warn when a change creates a combination that was not there before."""
    before = segregation_warnings_for_codes(before_codes)
    before_keys = {rule["key"] for rule in before}
    return [
        rule
        for rule in segregation_warnings_for_codes(after_codes)
        if rule["key"] not in before_keys
    ]


def institution_forbids_segregation(institution):
    if institution is None:
        return False
    settings = getattr(institution, "settings", None) or {}
    return bool(
        settings.get("forbid_segregation_of_duties")
        or settings.get("forbid_segregation")
    )


def _require_sod_acknowledgement(target, before_codes, after_codes, sod_ack):
    warnings = new_segregation_warnings(before_codes, after_codes)
    if not warnings:
        return []
    labels = "; ".join(rule["label"] for rule in warnings)
    if institution_forbids_segregation(getattr(target, "institution", None)):
        raise ValidationError(
            "This institution forbids this combination of duties: "
            f"{labels}. Choose a different role or permission."
        )
    acknowledgement = str(sod_ack or "").strip()
    if len(acknowledgement) < SOD_ACK_MIN:
        raise ValidationError(
            "This combination of duties is risky: "
            f"{labels}. Type the acknowledgement shown on the screen to confirm "
            "you understand the risk."
        )
    return warnings


def permission_catalogue():
    """Every catalogued permission with its area and protection flag."""
    rows = []
    for code, description, category in PERMISSIONS:
        rows.append(
            {
                "code": code,
                "description": description,
                "category": category,
                "area": area_for(code),
                "protected": is_protected(code),
            }
        )
    return rows


def grouped_catalogue():
    """The catalogue grouped into the documented areas, in display order."""
    groups = {name: [] for name in AREA_ORDER}
    for row in permission_catalogue():
        groups[row["area"]].append(row)
    return [
        {"name": name, "permissions": groups[name]}
        for name in AREA_ORDER
        if groups[name]
    ]


# ---------- current state -------------------------------------------------


def override_map(user, *, include_expired=True):
    rows = UserPermissionOverride.all_objects.filter(
        user_id=user.pk, institution_id=getattr(user, "institution_id", None)
    ).select_related("permission", "granted_by")
    result = {}
    for row in rows:
        if include_expired or not row.is_expired:
            result[row.permission.code] = row
    return result


def state_for(user, code, *, sources=None, overrides=None):
    """Return ``allow``, ``block`` or ``role`` for one permission."""
    overrides = override_map(user) if overrides is None else overrides
    row = overrides.get(code)
    if row is not None and not row.is_expired:
        return (
            "allow"
            if row.effect == UserPermissionOverride.Effect.GRANT
            else "block"
        )
    return "role"


def source_label(sources):
    if not sources:
        return ""
    first = sources[0]
    if first["kind"] == "primary":
        return f"{first['role']} role"
    if first["kind"] == "extra":
        return f"{first['role']}, added for this person"
    return f"{first['role']} (legacy role)"


def describe_permissions(user):
    """Everything the account pages need, grouped by area.

    The result includes the role source, the active override, an expired
    override where one exists, and a human label for the effective state.
    """
    sources = role_permission_sources(user)
    overrides = override_map(user)
    groups = {name: [] for name in AREA_ORDER}
    additions = removals = 0
    for row in permission_catalogue():
        code = row["code"]
        role_sources = sources.get(code, [])
        override = overrides.get(code)
        active = override is not None and not override.is_expired
        if active and override.effect == UserPermissionOverride.Effect.DENY:
            state, effective = "block", False
            label = f"Blocked for this person on {override.created:%d %b %Y}"
            removals += 1
        elif active and override.effect == UserPermissionOverride.Effect.GRANT:
            state, effective = "allow", True
            label = "Allowed for this person"
            additions += 1
        else:
            state = "role"
            effective = bool(role_sources)
            label = source_label(role_sources) or "Not in the role"
        entry = {
            **row,
            "state": state,
            "effective": effective,
            "label": label,
            "sources": role_sources,
            "override": override,
            "expired": bool(override and override.is_expired),
        }
        groups[row["area"]].append(entry)
    return {
        "groups": [
            {"name": name, "permissions": groups[name]}
            for name in AREA_ORDER
            if groups[name]
        ],
        "additions": additions,
        "removals": removals,
        "overrides": overrides,
    }


# ---------- validation and safeguards -------------------------------------


def _same_institution(actor, target):
    return (
        getattr(actor, "institution_id", None) is not None
        and getattr(actor, "institution_id", None) == getattr(target, "institution_id", None)
    )


def can_manage_account(actor, target):
    """Return ``(allowed, message)`` for this actor/target pair."""
    if target is None:
        return False, "Choose an account."
    if not getattr(actor, "is_authenticated", False):
        return False, "Sign in first."
    if target.pk == getattr(actor, "pk", None):
        return False, "You cannot change your own permissions."
    if not _same_institution(actor, target):
        return False, "That account belongs to another institution."
    if getattr(target, "is_platform_admin", False):
        return False, "Platform administrators are managed in the platform area."
    if getattr(target, "is_superuser", False) and not actor.is_superuser:
        return False, "You cannot edit an account above your own level."
    if actor.is_superuser:
        return True, ""
    target_admin = is_institution_admin(target)
    actor_admin = is_institution_admin(actor)
    if target_admin and not actor_admin:
        return False, "You cannot edit an administrator above your own level."
    if not actor_admin:
        actor_codes = permission_codes_for(actor)
        target_role_codes = set(role_permission_sources(target))
        if not target_role_codes <= actor_codes:
            return False, "That account holds permissions above your own level."
    return True, ""


def _actor_holds(actor, code):
    return bool(getattr(actor, "is_superuser", False) or user_has_code(actor, code))


def _parse_expiry(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        expiry = value
    else:
        text = str(value).strip()
        expiry = parse_datetime(text)
        if expiry is None:
            day = parse_date(text)
            if day is not None:
                expiry = datetime.combine(day, time(23, 59, 59))
    if expiry is None:
        raise ValidationError("Enter the expiry as a date (for example 2026-12-31).")
    if timezone.is_naive(expiry):
        expiry = timezone.make_aware(expiry)
    if expiry <= timezone.now():
        raise ValidationError("The expiry date must be in the future.")
    return expiry


def _has_admin_access(user):
    """True when the account is an administrator by main or extra role."""
    if getattr(user, "is_superuser", False):
        return True
    if is_institution_admin(user):
        return True
    role_ids = active_extra_role_ids(user)
    if not role_ids:
        return False
    return Role.all_objects.filter(
        pk__in=role_ids, code="institution_admin"
    ).exists()


def _other_active_admin_exists(target):
    from accounts.models import User

    institution_id = getattr(target, "institution_id", None)
    if institution_id is None:
        return False
    others = User.objects.filter(
        institution_id=institution_id, is_active=True
    ).exclude(pk=target.pk).select_related("primary_role")
    return any(_has_admin_access(user) for user in others)


def _ensure_admin_rights_remain(
    target, *, new_primary_role=None, remove_role=None, remove_all_extra=False
):
    """Refuse a change that leaves the institution with no administrator."""
    if not target.is_active or not _has_admin_access(target):
        return
    if new_primary_role is not None:
        primary_stays = new_primary_role.code == "institution_admin"
    else:
        primary_stays = is_institution_admin(target)
    remaining_extra = set() if remove_all_extra else active_extra_role_ids(target)
    if remove_role is not None:
        remaining_extra.discard(remove_role.pk)
    extra_admin = Role.all_objects.filter(
        pk__in=remaining_extra, code="institution_admin"
    ).exists()
    if primary_stays or extra_admin:
        return
    if not _other_active_admin_exists(target):
        raise ValidationError(
            "This is the last active administrator. Add another administrator "
            "before removing their administrator rights."
        )


def _last_admin_guard(target, code, effect):
    if effect != UserPermissionOverride.Effect.DENY:
        return
    if code not in CRITICAL_ADMIN_CODES:
        return
    if not target.is_active or not _has_admin_access(target):
        return
    if not _other_active_admin_exists(target):
        raise ValidationError(
            "This is the last active administrator. Add another administrator "
            "before blocking their account-management permissions."
        )


def validate_change(
    actor,
    target,
    code,
    effect,
    reason,
    *,
    expires_at=None,
    confirm_sensitive=False,
    sod_ack="",
):
    """Raise ``ValidationError`` when a change must not be made."""
    allowed, message = can_manage_account(actor, target)
    if not allowed:
        raise ValidationError(message)

    permission = Permission.objects.filter(code=code).first()
    if permission is None:
        raise ValidationError("That permission does not exist.")
    if code in PLATFORM_ONLY or code.startswith("platform."):
        raise ValidationError(
            "Platform permissions are managed by the platform team, not inside an institution."
        )

    clean_reason = str(reason or "").strip()
    protected = is_protected(code)
    minimum = PROTECTED_MIN_REASON if protected else MIN_REASON
    if len(clean_reason) < minimum:
        if protected:
            raise ValidationError(
                "This is a protected permission. Give a reason of at least "
                f"{PROTECTED_MIN_REASON} characters."
            )
        raise ValidationError(
            f"Give a reason of at least {MIN_REASON} characters."
        )
    if protected and not confirm_sensitive:
        raise ValidationError(
            "This permission is in a protected category. Confirm that you "
            "understand the extra responsibility before saving."
        )

    parsed_expiry = _parse_expiry(expires_at)
    if protected and effect is not None and parsed_expiry is None:
        raise ValidationError(
            "This is a protected permission. Choose an expiry date so the "
            "temporary access ends automatically."
        )

    if effect == UserPermissionOverride.Effect.GRANT and not _actor_holds(actor, code):
        raise ValidationError("You cannot give a permission you do not hold yourself.")

    _last_admin_guard(target, code, effect)

    before_codes = permission_codes_snapshot(target)
    after_codes = set(before_codes)
    if effect == UserPermissionOverride.Effect.GRANT:
        after_codes.add(code)
    elif effect == UserPermissionOverride.Effect.DENY:
        after_codes.discard(code)
    sod_warnings = _require_sod_acknowledgement(
        target, before_codes, after_codes, sod_ack
    )

    return {
        "permission": permission,
        # A reason is human-written; strip anything that looks like a key,
        # token or password before it reaches the audit trail or an email.
        "reason": sanitize_detail(clean_reason, limit=500),
        "expires_at": parsed_expiry,
        "sod_warnings": sod_warnings,
    }


def _state_label(user, code, sources=None, overrides=None):
    state = state_for(user, code, sources=sources, overrides=overrides)
    return {
        "role": "From role",
        "allow": "Allow",
        "block": "Block",
    }[state]


def preview_change(
    actor,
    target,
    code,
    effect,
    reason="",
    *,
    expires_at=None,
    confirm_sensitive=False,
    sod_ack="",
):
    """Describe one proposed change without writing anything.

    ``effect`` is ``grant``, ``deny`` or ``None`` (remove the override and
    return to the role baseline). Errors are returned, not raised, so a bulk
    preview can show every account in one table.
    """
    sources = role_permission_sources(target)
    overrides = override_map(target)
    before_state = state_for(target, code, sources=sources, overrides=overrides)
    if effect == UserPermissionOverride.Effect.GRANT:
        after_state = "allow"
    elif effect == UserPermissionOverride.Effect.DENY:
        after_state = "block"
    else:
        after_state = "role"
    description = next(
        (desc for item, desc, _cat in PERMISSIONS if item == code), code
    )
    result = {
        "target": target,
        "code": code,
        "description": description,
        "area": area_for(code),
        "protected": is_protected(code),
        "before_state": before_state,
        "after_state": after_state,
        "before": _state_label(target, code, sources=sources, overrides=overrides),
        "after": {"role": "From role", "allow": "Allow", "block": "Block"}[after_state],
        "changed": before_state != after_state,
        "effect": effect,
        "reason": reason,
        "expires_at": expires_at,
        "confirm_sensitive": confirm_sensitive,
        "sod_warnings": [],
        "error": "",
    }
    try:
        checked = validate_change(
            actor,
            target,
            code,
            effect,
            reason,
            expires_at=expires_at,
            confirm_sensitive=confirm_sensitive,
            sod_ack=sod_ack,
        )
    except ValidationError as exc:
        result["error"] = "; ".join(exc.messages)
        result["allowed"] = False
    else:
        result["allowed"] = True
        result["sod_warnings"] = checked.get("sod_warnings", [])
    return result


# ---------- writing -------------------------------------------------------


def _invalidate_target(target):
    if hasattr(target, "_permission_codes"):
        delattr(target, "_permission_codes")
    from core.cache import bump_permission_version, invalidate_permissions

    bump_permission_version()
    invalidate_permissions(target)


def _notify_change(target, actor, code, effect, reason):
    description = next(
        (desc for item, desc, _cat in PERMISSIONS if item == code), code
    )
    if effect == UserPermissionOverride.Effect.GRANT:
        headline = "A permission was added to your account"
        phrase = "added"
    elif effect == UserPermissionOverride.Effect.DENY:
        headline = "A permission was blocked on your account"
        phrase = "blocked"
    else:
        headline = "A permission change was removed from your account"
        phrase = "returned to the role default"
    link = reverse("my_permissions")
    actor_name = "the institution" if actor is None else (
        getattr(actor, "get_full_name", lambda: "")() or getattr(actor, "username", "")
    )
    body = (
        f"{description} ({code}) was {phrase} for your account by {actor_name}.\n"
        f"Reason: {reason}\n"
        f"You can see the change at {absolute_url(link)}."
    )
    notify(target, headline, body, link=link, category="permissions")
    if getattr(target, "email", ""):
        send_email(
            PERMISSION_CHANGED,
            target.email,
            f"Your permissions at {getattr(target.institution, 'name', 'your institution')} changed",
            body,
            institution=getattr(target, "institution", None),
            related_object=target,
        )


def _notify_expiry(row):
    """Tell the person that a temporary change has stopped applying."""
    code = row.permission.code
    description = next(
        (desc for item, desc, _cat in PERMISSIONS if item == code), code
    )
    was = "added" if row.effect == UserPermissionOverride.Effect.GRANT else "blocked"
    link = reverse("my_permissions")
    body = (
        f"The temporary permission change for {description} ({code}) has expired. "
        f"It had been {was} for your account; your role now applies as normal.\n"
        f"You can see your current permissions at {absolute_url(link)}."
    )
    notify(
        row.user,
        "A temporary permission change has ended",
        body,
        link=link,
        category="permissions",
    )
    if getattr(row.user, "email", ""):
        send_email(
            PERMISSION_CHANGED,
            row.user.email,
            f"Your permissions at {getattr(row.institution, 'name', 'your institution')} changed",
            body,
            institution=row.institution,
            related_object=row.user,
        )


@transaction.atomic
def set_override(
    actor,
    target,
    code,
    effect,
    reason,
    *,
    expires_at=None,
    confirm_sensitive=False,
    sod_ack="",
    request=None,
):
    """Add, change or remove one override. Returns the row, or ``None``.

    ``effect=None`` removes the override and returns the account to whatever
    its role says.
    """
    checked = validate_change(
        actor,
        target,
        code,
        effect,
        reason,
        expires_at=expires_at,
        confirm_sensitive=confirm_sensitive,
        sod_ack=sod_ack,
    )
    permission = checked["permission"]
    existing = UserPermissionOverride.all_objects.filter(
        institution_id=target.institution_id,
        user=target,
        permission=permission,
    ).first()
    before = None
    if existing is not None:
        before = {
            "effect": existing.effect,
            "expires_at": existing.expires_at.isoformat() if existing.expires_at else None,
            "reason": existing.reason,
        }

    if effect is None:
        if existing is None:
            return None
        existing.delete()
        action = "permission.override_removed"
        after = {"effect": "", "permission": code}
    else:
        row, _created = UserPermissionOverride.all_objects.update_or_create(
            institution_id=target.institution_id,
            user=target,
            permission=permission,
            defaults={
                "effect": effect,
                "reason": checked["reason"],
                "granted_by": actor if getattr(actor, "is_authenticated", False) else None,
                "expires_at": checked["expires_at"],
            },
        )
        action = (
            "permission.override_granted"
            if effect == UserPermissionOverride.Effect.GRANT
            else "permission.override_denied"
        )
        after = {
            "effect": effect,
            "permission": code,
            "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        }

    log_action(
        actor,
        action,
        instance=target,
        before=before,
        after={**after, "reason": checked["reason"]},
        request=request,
        model_name="UserPermissionOverride",
        object_id=str(target.pk),
    )
    _invalidate_target(target)
    _notify_change(target, actor, code, effect, checked["reason"])
    return existing if effect is None else row


def remove_override(actor, target, code, reason, *, request=None):
    return set_override(actor, target, code, None, reason, request=request)


@transaction.atomic
def reset_overrides(actor, target, reason, *, confirm_sensitive=False, request=None):
    """Remove every override for one account and audit the reset."""
    allowed, message = can_manage_account(actor, target)
    if not allowed:
        raise ValidationError(message)
    clean_reason = str(reason or "").strip()
    rows = list(
        UserPermissionOverride.all_objects.filter(
            institution_id=target.institution_id, user=target
        ).select_related("permission")
    )
    removes_protected = any(
        not row.is_expired and is_protected(row.permission.code) for row in rows
    )
    minimum = PROTECTED_MIN_REASON if removes_protected else MIN_REASON
    if len(clean_reason) < minimum:
        if removes_protected:
            raise ValidationError(
                "This account has a protected permission. Give a reason of at "
                f"least {PROTECTED_MIN_REASON} characters."
            )
        raise ValidationError(f"Give a reason of at least {MIN_REASON} characters.")
    if removes_protected and not confirm_sensitive:
        raise ValidationError(
            "This account has protected permissions. Confirm the reset before saving."
        )
    before = [
        {
            "permission": row.permission.code,
            "effect": row.effect,
            "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        }
        for row in rows
    ]
    if rows:
        UserPermissionOverride.all_objects.filter(pk__in=[row.pk for row in rows]).delete()
    log_action(
        actor,
        "permission.overrides_reset",
        instance=target,
        before={"overrides": before},
        after={"overrides": [], "reason": sanitize_detail(clean_reason, limit=500)},
        request=request,
        model_name="UserPermissionOverride",
        object_id=str(target.pk),
    )
    _invalidate_target(target)
    if rows:
        _notify_change(
            target,
            actor,
            rows[0].permission.code,
            None,
            sanitize_detail(clean_reason, limit=500),
        )
    return len(rows)


# ---------- roles ---------------------------------------------------------


def _role_codes(role):
    return {link.permission.code for link in role.role_permissions.all()}


def role_has_platform_permissions(role):
    return any(
        code in PLATFORM_ONLY or code.startswith("platform.")
        for code in _role_codes(role)
    )


def role_is_protected(role):
    return any(is_protected(code) for code in _role_codes(role))


def available_roles(actor, target=None, query="", exclude_ids=None):
    """Roles this actor may give this person, in plain-English order.

    The list never includes a role from another institution or a role carrying
    a platform permission. A non-superuser only sees roles whose permissions
    they hold themselves, so the screen cannot tempt an escalation.
    """
    if not getattr(actor, "is_authenticated", False):
        return []
    if target is not None:
        allowed, _message = can_manage_account(actor, target)
        if not allowed:
            return []
    excluded = {int(pk) for pk in (exclude_ids or ()) if str(pk).isdigit()}
    roles = list(
        Role.all_objects.filter(
            institution_id=getattr(actor, "institution_id", None)
        )
        .exclude(pk__in=excluded)
        .prefetch_related("role_permissions__permission")
        .order_by("name")
    )
    actor_codes = None if actor.is_superuser else permission_codes_snapshot(actor)
    needle = str(query or "").strip().lower()
    rows = []
    for role in roles:
        codes = _role_codes(role)
        if role_has_platform_permissions(role):
            continue
        if actor_codes is not None and not codes <= actor_codes:
            continue
        if needle and needle not in (
            f"{role.name} {role.code} {role.description}".lower()
        ):
            continue
        role.permission_count = len(codes)
        role.codes_preview = sorted(codes)
        rows.append(role)
    return rows


def extra_roles_for_account(target, now=None):
    """Every extra role on one account, with its dated assignment state.

    A role that was added through the old many-to-many relation without an
    assignment row is shown as applying indefinitely, exactly as it behaves.
    Future-dated and expired rows stay visible so an administrator can see what
    is scheduled and what has already lapsed.
    """
    if target is None:
        return []
    now = now or timezone.now()
    rows = {
        row.role_id: row
        for row in extra_role_assignments_for(
            target, include_expired=True, now=now
        )
    }
    institution_id = getattr(target, "institution_id", None)
    roles = (
        target.extra_roles.all()
        .filter(institution_id=institution_id)
        .prefetch_related("role_permissions")
        .order_by("name")
    )
    result = []
    for role in roles:
        row = rows.get(role.pk)
        if row is None:
            status = "indefinite"
        elif row.starts_at is not None and row.starts_at > now:
            status = "scheduled"
        elif row.expires_at is not None and row.expires_at <= now:
            status = "expired"
        else:
            status = "active"
        result.append(
            {
                "role": role,
                "assignment": row,
                "status": status,
                "active": status in {"active", "indefinite"},
                "starts_at": row.starts_at if row is not None else None,
                "expires_at": row.expires_at if row is not None else None,
                "reason": row.reason if row is not None else "",
                "assigned_by": row.assigned_by if row is not None else None,
                "permission_count": len(_role_codes(role)),
                "protected": role_is_protected(role),
            }
        )
    return result


def extra_role_badge(entry):
    """A short, human label for one :func:`extra_roles_for_account` entry."""
    if entry["status"] == "scheduled":
        return "Starts later"
    if entry["status"] == "expired":
        return "Expired"
    if entry["status"] == "indefinite":
        return "No end date"
    return "Active"


def _parse_start(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        start = value
    else:
        text = str(value).strip()
        start = parse_datetime(text)
        if start is None:
            day = parse_date(text)
            if day is not None:
                start = datetime.combine(day, time.min)
    if start is None:
        raise ValidationError("Enter the start as a date (for example 2026-01-31).")
    if timezone.is_naive(start):
        start = timezone.make_aware(start)
    return start


def _role_assignment_reason(reason, protected):
    clean_reason = str(reason or "").strip()
    minimum = PROTECTED_MIN_REASON if protected else MIN_REASON
    if len(clean_reason) < minimum:
        if protected:
            raise ValidationError(
                "This role includes protected permissions. Give a reason of at "
                f"least {PROTECTED_MIN_REASON} characters."
            )
        raise ValidationError(f"Give a reason of at least {MIN_REASON} characters.")
    return sanitize_detail(clean_reason, limit=500)


def validate_role_grant(
    actor,
    target,
    role,
    reason,
    *,
    starts_at=None,
    expires_at=None,
    confirm_sensitive=False,
    sod_ack="",
):
    """Raise when this extra role must not be granted."""
    allowed, message = can_manage_account(actor, target)
    if not allowed:
        raise ValidationError(message)
    if role is None or role.pk is None:
        raise ValidationError("Choose a role to add.")
    if role.institution_id != getattr(target, "institution_id", None):
        raise ValidationError("Choose a role from this institution.")
    if role_has_platform_permissions(role):
        raise ValidationError(
            "That role carries a platform permission. Platform access is managed "
            "by the platform team, not inside an institution."
        )
    codes = _role_codes(role)
    if not actor.is_superuser:
        actor_codes = permission_codes_snapshot(actor)
        if not codes <= actor_codes:
            raise ValidationError(
                "You cannot give a role with permissions you do not hold yourself."
            )
    protected = role_is_protected(role)
    clean_reason = _role_assignment_reason(reason, protected)
    if protected and not confirm_sensitive:
        raise ValidationError(
            "This role includes protected permissions. Confirm that you "
            "understand the extra responsibility before saving."
        )
    start = _parse_start(starts_at)
    expiry = _parse_expiry(expires_at)
    if protected and expiry is None:
        raise ValidationError(
            "This role includes protected permissions. Choose an expiry date."
        )
    if start is not None and expiry is not None and expiry <= start:
        raise ValidationError("The expiry date must be after the start date.")
    before_codes = permission_codes_snapshot(target)
    after_codes = before_codes | codes
    sod_warnings = _require_sod_acknowledgement(
        target, before_codes, after_codes, sod_ack
    )
    return {
        "role": role,
        "reason": clean_reason,
        "starts_at": start,
        "expires_at": expiry,
        "sod_warnings": sod_warnings,
    }


def _notify_role_change(target, actor, role, action, reason, *, expires_at=None):
    phrases = {
        "add": "added to",
        "remove": "removed from",
        "primary": "set as the main role for",
        "reset": "removed from",
    }
    headline = {
        "add": "A role was added to your account",
        "remove": "A role was removed from your account",
        "primary": "Your main role changed",
        "reset": "Extra access was removed from your account",
    }[action]
    phrase = phrases[action]
    link = reverse("my_permissions")
    actor_name = "the institution" if actor is None else (
        getattr(actor, "get_full_name", lambda: "")() or getattr(actor, "username", "")
    )
    expiry_line = (
        f" It stops applying on {expires_at:%d %b %Y %H:%M}."
        if expires_at is not None
        else ""
    )
    body = (
        f"The role {role.name} ({role.code}) was {phrase} your account by "
        f"{actor_name}.{expiry_line}\n"
        f"Reason: {reason}\n"
        f"You can see your roles and permissions at {absolute_url(link)}."
    )
    notify(target, headline, body, link=link, category="permissions")
    if getattr(target, "email", ""):
        send_email(
            PERMISSION_CHANGED,
            target.email,
            f"Your access at {getattr(target.institution, 'name', 'your institution')} changed",
            body,
            institution=getattr(target, "institution", None),
            related_object=target,
        )


@transaction.atomic
def add_extra_role(
    actor,
    target,
    role,
    reason,
    *,
    starts_at=None,
    expires_at=None,
    confirm_sensitive=False,
    sod_ack="",
    request=None,
):
    """Add (or re-date) one extra role for one account only."""
    checked = validate_role_grant(
        actor,
        target,
        role,
        reason,
        starts_at=starts_at,
        expires_at=expires_at,
        confirm_sensitive=confirm_sensitive,
        sod_ack=sod_ack,
    )
    existing = UserExtraRole.all_objects.filter(
        institution_id=target.institution_id, user=target, role=role
    ).first()
    before = None
    if existing is not None:
        before = {
            "role": role.code,
            "reason": existing.reason,
            "starts_at": existing.starts_at.isoformat() if existing.starts_at else None,
            "expires_at": existing.expires_at.isoformat() if existing.expires_at else None,
        }
    row, _created = UserExtraRole.all_objects.update_or_create(
        institution_id=target.institution_id,
        user=target,
        role=role,
        defaults={
            "reason": checked["reason"],
            "assigned_by": actor if getattr(actor, "is_authenticated", False) else None,
            "starts_at": checked["starts_at"],
            "expires_at": checked["expires_at"],
        },
    )
    target.extra_roles.add(role)
    log_action(
        actor,
        "permission.extra_role_added",
        instance=target,
        before=before,
        after={
            "role": role.code,
            "name": role.name,
            "reason": checked["reason"],
            "starts_at": row.starts_at.isoformat() if row.starts_at else None,
            "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        },
        request=request,
        model_name="UserExtraRole",
        object_id=str(target.pk),
    )
    _invalidate_target(target)
    _notify_role_change(
        target,
        actor,
        role,
        "add",
        checked["reason"],
        expires_at=row.expires_at,
    )
    return row


@transaction.atomic
def remove_extra_role(actor, target, role, reason, *, confirm_sensitive=False, request=None):
    """Remove one extra role from one account."""
    allowed, message = can_manage_account(actor, target)
    if not allowed:
        raise ValidationError(message)
    if role is None or role.institution_id != getattr(target, "institution_id", None):
        raise ValidationError("Choose a role from this institution.")
    protected = role_is_protected(role)
    clean_reason = _role_assignment_reason(reason, protected)
    if protected and not confirm_sensitive:
        raise ValidationError(
            "This role includes protected permissions. Confirm the removal before saving."
        )
    _ensure_admin_rights_remain(target, remove_role=role)
    row = UserExtraRole.all_objects.filter(
        institution_id=target.institution_id, user=target, role=role
    ).first()
    before = {
        "role": role.code,
        "name": role.name,
        "reason": getattr(row, "reason", ""),
        "starts_at": row.starts_at.isoformat() if row and row.starts_at else None,
        "expires_at": row.expires_at.isoformat() if row and row.expires_at else None,
    }
    target.extra_roles.remove(role)
    if row is not None:
        row.delete()
    log_action(
        actor,
        "permission.extra_role_removed",
        instance=target,
        before=before,
        after={"role": role.code, "reason": clean_reason},
        request=request,
        model_name="UserExtraRole",
        object_id=str(target.pk),
    )
    _invalidate_target(target)
    _notify_role_change(target, actor, role, "remove", clean_reason)
    return True


@transaction.atomic
def set_primary_role(
    actor,
    target,
    role,
    reason,
    *,
    confirm_sensitive=False,
    sod_ack="",
    request=None,
):
    """Change the main role for one account, without touching anybody else."""
    allowed, message = can_manage_account(actor, target)
    if not allowed:
        raise ValidationError(message)
    if role is None or role.institution_id != getattr(target, "institution_id", None):
        raise ValidationError("Choose a role from this institution.")
    if role_has_platform_permissions(role):
        raise ValidationError(
            "That role carries a platform permission. Platform access is managed "
            "by the platform team, not inside an institution."
        )
    codes = _role_codes(role)
    if not actor.is_superuser:
        actor_codes = permission_codes_snapshot(actor)
        if not codes <= actor_codes:
            raise ValidationError(
                "You cannot set a main role with permissions you do not hold yourself."
            )
    protected = role_is_protected(role)
    clean_reason = _role_assignment_reason(reason, protected)
    if protected and not confirm_sensitive:
        raise ValidationError(
            "This role includes protected permissions. Confirm that you "
            "understand the extra responsibility before saving."
        )
    _ensure_admin_rights_remain(target, new_primary_role=role)
    before_codes = permission_codes_snapshot(target)
    after_codes = (before_codes - _role_codes(target.primary_role)) | codes if target.primary_role else before_codes | codes
    _require_sod_acknowledgement(target, before_codes, after_codes, sod_ack)
    before = role_code_for(target) or target.role
    target.primary_role = role
    target.role = legacy_role_for(role)
    target.save(update_fields=["primary_role", "role"])
    log_action(
        actor,
        "permission.primary_role_changed",
        instance=target,
        before={"role": before},
        after={"role": role.code, "name": role.name, "reason": clean_reason},
        request=request,
        model_name="Role",
        object_id=str(target.pk),
    )
    _invalidate_target(target)
    _notify_role_change(target, actor, role, "primary", clean_reason)
    return target


@transaction.atomic
def remove_all_extra_access(
    actor, target, reason, *, confirm_sensitive=False, request=None
):
    """Remove every extra role and individual permission in one action."""
    allowed, message = can_manage_account(actor, target)
    if not allowed:
        raise ValidationError(message)
    role_rows = list(
        UserExtraRole.all_objects.filter(
            institution_id=target.institution_id, user=target
        ).select_related("role")
    )
    overrides = list(
        UserPermissionOverride.all_objects.filter(
            institution_id=target.institution_id, user=target
        ).select_related("permission")
    )
    extra_roles = list(target.extra_roles.all())
    protected = any(
        role_is_protected(row.role) for row in role_rows
    ) or any(
        not row.is_expired and is_protected(row.permission.code) for row in overrides
    )
    clean_reason = _role_assignment_reason(reason, protected)
    if protected and not confirm_sensitive:
        raise ValidationError(
            "This account has protected access. Confirm the removal before saving."
        )
    _ensure_admin_rights_remain(target, remove_all_extra=True)
    before = {
        "extra_roles": [row.role.code for row in role_rows],
        "permissions": [
            {
                "permission": row.permission.code,
                "effect": row.effect,
                "expires_at": row.expires_at.isoformat() if row.expires_at else None,
            }
            for row in overrides
        ],
    }
    for role in extra_roles:
        target.extra_roles.remove(role)
    if role_rows:
        UserExtraRole.all_objects.filter(
            pk__in=[row.pk for row in role_rows]
        ).delete()
    if overrides:
        UserPermissionOverride.all_objects.filter(
            pk__in=[row.pk for row in overrides]
        ).delete()
    log_action(
        actor,
        "permission.extra_access_removed",
        instance=target,
        before=before,
        after={"extra_roles": [], "permissions": [], "reason": clean_reason},
        request=request,
        model_name="UserExtraRole",
        object_id=str(target.pk),
    )
    _invalidate_target(target)
    if role_rows or overrides:
        link = reverse("my_permissions")
        conn = "the institution" if actor is None else (
            getattr(actor, "get_full_name", lambda: "")() or getattr(actor, "username", "")
        )
        body = (
            f"All extra roles and individual permission changes were removed from "
            f"your account by {conn}.\nReason: {clean_reason}\n"
            f"Your main role now applies as normal: {absolute_url(link)}."
        )
        notify(
            target,
            "Extra access was removed from your account",
            body,
            link=link,
            category="permissions",
        )
        if getattr(target, "email", ""):
            send_email(
                PERMISSION_CHANGED,
                target.email,
                f"Your access at {getattr(target.institution, 'name', 'your institution')} changed",
                body,
                institution=getattr(target, "institution", None),
                related_object=target,
            )
    return {
        "roles": len(role_rows),
        "permissions": len(overrides),
    }


# ---------- bulk ----------------------------------------------------------


def bulk_preview(
    actor,
    targets,
    code,
    effect,
    reason,
    *,
    expires_at=None,
    confirm_sensitive=False,
    sod_ack="",
):
    return [
        preview_change(
            actor,
            target,
            code,
            effect,
            reason,
            expires_at=expires_at,
            confirm_sensitive=confirm_sensitive,
            sod_ack=sod_ack,
        )
        for target in targets
    ]


def bulk_apply(
    actor,
    targets,
    code,
    effect,
    reason,
    *,
    expires_at=None,
    confirm_sensitive=False,
    sod_ack="",
    request=None,
):
    """Apply the same change to several accounts and report each result."""
    results = []
    for target in targets:
        preview = preview_change(
            actor,
            target,
            code,
            effect,
            reason,
            expires_at=expires_at,
            confirm_sensitive=confirm_sensitive,
            sod_ack=sod_ack,
        )
        if not preview["allowed"] or not preview["changed"]:
            results.append(preview)
            continue
        try:
            set_override(
                actor,
                target,
                code,
                effect,
                reason,
                expires_at=expires_at,
                confirm_sensitive=confirm_sensitive,
                sod_ack=sod_ack,
                request=request,
            )
        except ValidationError as exc:
            preview["error"] = "; ".join(exc.messages)
            preview["allowed"] = False
        results.append(preview)
    applied = sum(1 for row in results if row["allowed"] and row["changed"] and not row["error"])
    log_action(
        actor,
        "permission.bulk_applied",
        before=None,
        after={
            "permission": code,
            "effect": effect,
            "reason": sanitize_detail(str(reason or "").strip(), limit=500),
            "requested": len(results),
            "applied": applied,
        },
        request=request,
        model_name="UserPermissionOverride",
    )
    return results


# ---------- expiry and reports -------------------------------------------


def expire_overrides(now=None, *, institution=None):
    """Audit and remove overrides whose expiry date has passed.

    The institution report passes its own institution so an administrator can
    tidy their tenant without touching anybody else's rows. The management
    command leaves ``institution`` unset to sweep every tenant.
    """
    now = now or timezone.now()
    query = UserPermissionOverride.all_objects.filter(
        expires_at__isnull=False, expires_at__lte=now
    )
    if institution is not None:
        query = query.filter(institution=institution)
    rows = list(
        query.select_related("permission", "user", "institution")
    )
    for row in rows:
        log_action(
            None,
            "permission.override_expired",
            instance=row.user,
            before={
                "permission": row.permission.code,
                "effect": row.effect,
                "expires_at": row.expires_at.isoformat() if row.expires_at else None,
            },
            after={"effect": "", "permission": row.permission.code},
            institution=row.institution,
            model_name="UserPermissionOverride",
            object_id=str(row.user_id),
        )
    if rows:
        UserPermissionOverride.all_objects.filter(pk__in=[row.pk for row in rows]).delete()
        from core.cache import bump_permission_version

        bump_permission_version()
        for row in rows:
            _notify_expiry(row)
    return len(rows)


def soon_expiring_overrides(institution, days=SOON_EXPIRING_DAYS, now=None):
    now = now or timezone.now()
    limit = now + timedelta(days=days)
    return (
        UserPermissionOverride.all_objects.filter(
            institution=institution,
            expires_at__isnull=False,
            expires_at__gt=now,
            expires_at__lte=limit,
        )
        .select_related("user", "permission", "granted_by")
        .order_by("expires_at")
    )


def soon_expiring_extra_roles(institution, days=SOON_EXPIRING_DAYS, now=None):
    """Dated extra-role assignments that will stop applying soon."""
    now = now or timezone.now()
    limit = now + timedelta(days=days)
    return (
        UserExtraRole.all_objects.filter(
            institution=institution,
            expires_at__isnull=False,
            expires_at__gt=now,
            expires_at__lte=limit,
        )
        .select_related("user", "role", "assigned_by")
        .order_by("expires_at")
    )


def custom_permission_report(institution, days=SOON_EXPIRING_DAYS, now=None):
    """One row per account with an override or an extra role.

    Both active and expired rows are included: the report is a record, not just
    a list of what applies today. ``next_expiry`` considers individual
    permissions and dated roles together, because either can end the extra
    access.
    """
    from django.db.models import Prefetch, Q

    from accounts.models import User

    now = now or timezone.now()
    soon_limit = now + timedelta(days=days)
    scoped_overrides = UserPermissionOverride.all_objects.filter(
        institution=institution
    ).select_related("permission", "granted_by")
    users = (
        User.objects.filter(institution=institution)
        .filter(
            Q(permission_overrides__institution=institution)
            | Q(extra_roles__institution=institution)
            | Q(extra_role_assignments__institution=institution)
        )
        .distinct()
        .select_related("primary_role")
        .prefetch_related(
            Prefetch(
                "permission_overrides",
                queryset=scoped_overrides,
                to_attr="report_overrides",
            ),
            "extra_roles",
            "staff_profile__departments",
        )
        .order_by("first_name", "last_name", "username")
    )
    rows = []
    for user in users:
        overrides = list(user.report_overrides)
        active = [row for row in overrides if not row.is_expired]
        grants = [
            row for row in active
            if row.effect == UserPermissionOverride.Effect.GRANT
        ]
        blocks = [
            row for row in active
            if row.effect == UserPermissionOverride.Effect.DENY
        ]
        expiring = [
            row for row in active
            if row.expires_at is not None and row.expires_at <= soon_limit
        ]
        role_entries = extra_roles_for_account(user, now=now)
        for entry in role_entries:
            entry["badge"] = extra_role_badge(entry)
        active_roles = [entry for entry in role_entries if entry["active"]]
        scheduled_roles = [
            entry for entry in role_entries if entry["status"] == "scheduled"
        ]
        expired_roles = [
            entry for entry in role_entries if entry["status"] == "expired"
        ]
        expiring_roles = [
            entry
            for entry in active_roles
            if entry["expires_at"] is not None
            and entry["expires_at"] <= soon_limit
        ]
        expiry_candidates = [
            row.expires_at
            for row in active
            if row.expires_at is not None
        ] + [
            entry["expires_at"]
            for entry in active_roles
            if entry["expires_at"] is not None
        ]
        next_expiry = min(expiry_candidates, default=None)
        protected = any(
            not row.is_expired and is_protected(row.permission.code)
            for row in overrides
        ) or any(entry["protected"] for entry in active_roles)
        departments = []
        profile = getattr(user, "staff_profile", None)
        if profile is not None:
            departments = [department.name for department in profile.departments.all()]
        role = getattr(user, "primary_role", None)
        rows.append(
            {
                "user": user,
                "name": user.get_full_name() or user.username,
                "username": user.username,
                "email": user.email,
                "role": getattr(role, "name", "") or user.get_role_display(),
                "role_code": getattr(role, "code", ""),
                "departments": departments,
                "granted": grants,
                "blocked": blocks,
                "active_count": len(active),
                "expired_count": len(overrides) - len(active),
                "extra_roles": role_entries,
                "active_extra_roles": active_roles,
                "scheduled_extra_roles": scheduled_roles,
                "expired_extra_roles": expired_roles,
                "extra_role_count": len(role_entries),
                "active_extra_role_count": len(active_roles),
                "expiring_roles": expiring_roles,
                "expiring": expiring,
                "next_expiry": next_expiry,
                "protected": protected,
            }
        )
    return rows


def send_expiry_reminders(institution=None, days=7, now=None):
    """Tell people and administrators before temporary access lapses.

    Returns a count of reminders sent. The command is meant to run daily; a
    cache guard keyed on the row and its expiry means running it twice in one
    day does not send the same reminder twice.
    """
    from django.core.cache import cache

    from core.cache import _key

    now = now or timezone.now()
    limit = now + timedelta(days=days)
    sent = 0

    def already_sent(kind, pk, expires_at):
        key = _key(
            "expiry-reminder",
            kind,
            pk,
            expires_at.isoformat() if expires_at else "",
        )
        if cache.get(key):
            return True
        cache.set(key, 1, 60 * 60 * 20)
        return False

    override_rows = UserPermissionOverride.all_objects.filter(
        expires_at__isnull=False,
        expires_at__gt=now,
        expires_at__lte=limit,
    )
    role_rows = UserExtraRole.all_objects.filter(
        expires_at__isnull=False,
        expires_at__gt=now,
        expires_at__lte=limit,
    )
    if institution is not None:
        override_rows = override_rows.filter(institution=institution)
        role_rows = role_rows.filter(institution=institution)
    override_rows = override_rows.select_related(
        "user", "permission", "institution"
    )
    role_rows = role_rows.select_related("user", "role", "institution")
    link = reverse("my_permissions")

    for row in override_rows:
        if already_sent("override", row.pk, row.expires_at):
            continue
        description = next(
            (
                desc
                for item, desc, _cat in PERMISSIONS
                if item == row.permission.code
            ),
            row.permission.code,
        )
        body = (
            f"Your temporary permission change for {description} "
            f"({row.permission.code}) ends on "
            f"{row.expires_at:%d %b %Y %H:%M}. Your role will apply as normal "
            f"afterwards.\nYou can see your access at {absolute_url(link)}."
        )
        notify(
            row.user,
            "A temporary permission change ends soon",
            body,
            link=link,
            category="permissions",
        )
        if getattr(row.user, "email", ""):
            send_email(
                PERMISSION_CHANGED,
                row.user.email,
                f"Your access at {row.institution.name} changes soon",
                body,
                institution=row.institution,
                related_object=row.user,
            )
        sent += 1

    for row in role_rows:
        if already_sent("role", row.pk, row.expires_at):
            continue
        body = (
            f"Your extra role {row.role.name} ({row.role.code}) ends on "
            f"{row.expires_at:%d %b %Y %H:%M}. Your main role will apply as "
            f"normal afterwards.\nYou can see your access at {absolute_url(link)}."
        )
        notify(
            row.user,
            "An extra role on your account ends soon",
            body,
            link=link,
            category="permissions",
        )
        if getattr(row.user, "email", ""):
            send_email(
                PERMISSION_CHANGED,
                row.user.email,
                f"Your access at {row.institution.name} changes soon",
                body,
                institution=row.institution,
                related_object=row.user,
            )
        sent += 1
    return sent
