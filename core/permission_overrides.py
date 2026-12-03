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

from accounts.user_admin import active_administrators, is_institution_admin
from core.access import (
    permission_codes_for,
    role_permission_sources,
    user_has_code,
)
from core.audit import log_action
from core.email_types import PERMISSION_CHANGED
from core.models import Permission, UserPermissionOverride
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
        return f"From role: {first['role']}"
    if first["kind"] == "extra":
        return f"Extra role: {first['role']}"
    return f"Legacy role: {first['role']}"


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
            label = "Blocked for you"
            removals += 1
        elif active and override.effect == UserPermissionOverride.Effect.GRANT:
            state, effective = "allow", True
            label = "Added for you"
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


def _last_admin_guard(target, code, effect):
    if effect != UserPermissionOverride.Effect.DENY:
        return
    if code not in CRITICAL_ADMIN_CODES:
        return
    if not target.is_active or not is_institution_admin(target):
        return
    institution = getattr(target, "institution", None)
    if institution is None:
        return
    if not active_administrators(institution, exclude=target).exists():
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
    minimum = PROTECTED_MIN_REASON if is_protected(code) else MIN_REASON
    if len(clean_reason) < minimum:
        if is_protected(code):
            raise ValidationError(
                "This is a protected permission. Give a reason of at least "
                f"{PROTECTED_MIN_REASON} characters."
            )
        raise ValidationError(
            f"Give a reason of at least {MIN_REASON} characters."
        )
    if is_protected(code) and not confirm_sensitive:
        raise ValidationError(
            "This permission is in a protected category. Confirm that you "
            "understand the extra responsibility before saving."
        )

    if effect == UserPermissionOverride.Effect.GRANT and not _actor_holds(actor, code):
        raise ValidationError("You cannot give a permission you do not hold yourself.")

    _last_admin_guard(target, code, effect)

    return {
        "permission": permission,
        # A reason is human-written; strip anything that looks like a key,
        # token or password before it reaches the audit trail or an email.
        "reason": sanitize_detail(clean_reason, limit=500),
        "expires_at": _parse_expiry(expires_at),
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
        "error": "",
    }
    try:
        validate_change(
            actor,
            target,
            code,
            effect,
            reason,
            expires_at=expires_at,
            confirm_sensitive=confirm_sensitive,
        )
    except ValidationError as exc:
        result["error"] = "; ".join(exc.messages)
        result["allowed"] = False
    else:
        result["allowed"] = True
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


def custom_permission_report(institution, days=SOON_EXPIRING_DAYS, now=None):
    """One row per account with at least one override (active or expired)."""
    from django.db.models import Prefetch

    from accounts.models import User

    now = now or timezone.now()
    soon_limit = now + timedelta(days=days)
    scoped_overrides = UserPermissionOverride.all_objects.filter(
        institution=institution
    ).select_related("permission", "granted_by")
    users = (
        User.objects.filter(
            institution=institution,
            permission_overrides__institution=institution,
        )
        .distinct()
        .select_related("primary_role")
        .prefetch_related(
            Prefetch(
                "permission_overrides",
                queryset=scoped_overrides,
                to_attr="report_overrides",
            ),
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
        next_expiry = min(
            (row.expires_at for row in active if row.expires_at is not None),
            default=None,
        )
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
                "expiring": expiring,
                "next_expiry": next_expiry,
            }
        )
    return rows
