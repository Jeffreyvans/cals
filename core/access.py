"""Permission checks.

Roles are data, so a check asks for a code, not a role name. The decorator
:class:`permission_required_code` protects a view; :func:`user_has_code` is the
same check for templates and services.
"""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import models
from django.http import Http404


def extra_role_assignments_for(user, *, include_expired=False, now=None):
    """The dated extra-role rows for one account, newest first.

    A role added through the legacy ``extra_roles`` relation without a row here
    is deliberately not invented as an assignment: it keeps applying as before.
    """
    from django.utils import timezone

    from core.models import UserExtraRole

    institution_id = getattr(user, "institution_id", None)
    if institution_id is None:
        return UserExtraRole.all_objects.none()
    now = now or timezone.now()
    query = UserExtraRole.all_objects.filter(
        user_id=user.pk, institution_id=institution_id
    ).select_related("role", "assigned_by")
    if not include_expired:
        query = query.filter(
            models.Q(starts_at__isnull=True) | models.Q(starts_at__lte=now)
        ).filter(
            models.Q(expires_at__isnull=True) | models.Q(expires_at__gt=now)
        )
    return query


def active_extra_role_ids(user, now=None):
    """Extra role ids whose dated assignment is active right now.

    Roles with no assignment row stay included for backwards compatibility.
    """
    from django.utils import timezone

    extra = getattr(user, "extra_roles", None)
    if extra is None:
        return set()
    ids = set(extra.values_list("pk", flat=True))
    if not ids:
        return set()
    from core.models import UserExtraRole

    institution_id = getattr(user, "institution_id", None)
    now = now or timezone.now()
    rows = UserExtraRole.all_objects.filter(
        user_id=user.pk,
        institution_id=institution_id,
        role_id__in=ids,
    ).values_list("role_id", "starts_at", "expires_at")
    assignments = {
        role_id: (starts_at, expires_at)
        for role_id, starts_at, expires_at in rows
    }
    active = set()
    for role_id in ids:
        assignment = assignments.get(role_id)
        if assignment is None:
            active.add(role_id)
            continue
        starts_at, expires_at = assignment
        if starts_at is not None and starts_at > now:
            continue
        if expires_at is not None and expires_at <= now:
            continue
        active.add(role_id)
    return active


def _roles_for_user(user, now=None):
    """The roles the user holds inside their own institution, right now."""
    from core.models import Role

    institution_id = getattr(user, "institution_id", None)
    if institution_id is None:
        return Role.all_objects.none()
    roles = Role.all_objects.filter(institution_id=institution_id)
    ids = set()
    primary = getattr(user, "primary_role", None)
    if primary is not None:
        ids.add(primary.pk)
    ids.update(active_extra_role_ids(user, now=now))
    legacy_code = None
    legacy_role = getattr(user, "role", "")
    if legacy_role:
        from core.roles import LEGACY_ROLE_MAP

        legacy_code = LEGACY_ROLE_MAP.get(legacy_role)
    if not ids and legacy_code is None:
        return Role.all_objects.none()
    q = models.Q(pk__in=ids)
    if legacy_code:
        q = q | models.Q(code=legacy_code)
    return roles.filter(q)


def role_permission_sources(user):
    """The permissions each role gives this user, with where they come from.

    The return value maps a permission code to a list of sources. A source is
    ``{"role": name, "code": role_code, "kind": "primary" | "extra" | "legacy"}``
    plus the dated assignment information for extra roles. The individual-account
    screen uses the same map to explain *why* somebody holds a permission before
    an override changes it.
    """
    sources = {}
    primary_id = getattr(user, "primary_role_id", None)
    extra_ids = active_extra_role_ids(user)
    assignments = {
        row.role_id: row
        for row in extra_role_assignments_for(user, include_expired=False)
    }
    roles = _roles_for_user(user).prefetch_related("role_permissions__permission")
    for role in roles:
        if primary_id and role.pk == primary_id:
            kind = "primary"
        elif role.pk in extra_ids:
            kind = "extra"
        else:
            kind = "legacy"
        source = {"role": role.name, "code": role.code, "kind": kind}
        assignment = assignments.get(role.pk)
        if assignment is not None:
            source.update(
                {
                    "assignment_id": assignment.pk,
                    "starts_at": assignment.starts_at,
                    "expires_at": assignment.expires_at,
                }
            )
        for link in role.role_permissions.all():
            sources.setdefault(link.permission.code, []).append(source)
    return sources


def active_overrides_for(user, now=None):
    """Grants, blocks and the earliest expiry for one account.

    Expired rows are deliberately ignored rather than deleted: the account
    page still shows that a permission once carried an expiry date, while the
    access check stops applying it the moment it lapses.
    """
    from django.db.models import Q
    from django.utils import timezone

    from core.models import UserPermissionOverride

    now = now or timezone.now()
    institution_id = getattr(user, "institution_id", None)
    if institution_id is None:
        return set(), set(), None
    rows = UserPermissionOverride.all_objects.filter(
        user_id=user.pk, institution_id=institution_id
    ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
    grants, blocks = set(), set()
    earliest = None
    for code, effect, expires_at in rows.values_list(
        "permission__code", "effect", "expires_at"
    ):
        if effect == UserPermissionOverride.Effect.DENY:
            blocks.add(code)
        else:
            grants.add(code)
        if expires_at is not None and (earliest is None or expires_at < earliest):
            earliest = expires_at
    return grants, blocks, earliest


def _permission_change_bounds(user, now=None):
    """Moments when this account's effective set changes by itself.

    A cached permission set must not outlive a temporary role or override, and
    it must not be used before a future-dated role starts. The caller caps the
    cache timeout at the earliest of these moments.
    """
    from django.db.models import Q
    from django.utils import timezone

    from core.models import UserExtraRole, UserPermissionOverride

    now = now or timezone.now()
    institution_id = getattr(user, "institution_id", None)
    if institution_id is None:
        return []
    bounds = list(
        UserPermissionOverride.all_objects.filter(
            user_id=user.pk,
            institution_id=institution_id,
            expires_at__gt=now,
        ).values_list("expires_at", flat=True)
    )
    extra_ids = set()
    extra = getattr(user, "extra_roles", None)
    if extra is not None:
        extra_ids = set(extra.values_list("pk", flat=True))
    if extra_ids:
        rows = UserExtraRole.all_objects.filter(
            user_id=user.pk,
            institution_id=institution_id,
            role_id__in=extra_ids,
        ).filter(Q(starts_at__gt=now) | Q(expires_at__gt=now))
        for starts_at, expires_at in rows.values_list("starts_at", "expires_at"):
            if starts_at is not None and starts_at > now:
                bounds.append(starts_at)
            if expires_at is not None and expires_at > now:
                bounds.append(expires_at)
    return [bound for bound in bounds if bound is not None]


def _compute_permission_codes(user, now=None):
    """Build the effective set from the database, ignoring every cache."""
    from core.models import RolePermission

    if user.is_superuser:
        return set(
            RolePermission.objects.values_list("permission__code", flat=True)
        ), None
    role_ids = list(_roles_for_user(user, now=now).values_list("id", flat=True))
    codes = set(
        RolePermission.objects.filter(role_id__in=role_ids).values_list(
            "permission__code", flat=True
        )
    )
    grants, blocks, earliest_expiry = active_overrides_for(user, now=now)
    return (codes | grants) - blocks, earliest_expiry


def permission_codes_snapshot(user):
    """The effective codes right now, bypassing both caches.

    The safeguards use this before writing anything, so a proposed change is
    judged against what the database actually says rather than a value stored
    on an older copy of the user object.
    """
    if not getattr(user, "is_authenticated", False):
        return set()
    return _compute_permission_codes(user)[0]


def permission_codes_for(user):
    """All permission codes this user holds (cached on the user object).

    The effective set is the role baseline (primary and extra roles) plus
    individual grants, minus individual blocks. A block always wins. Overrides
    and extra-role assignments that have passed their expiry date are ignored,
    and a future-dated role starts applying at its start time.
    """
    if not getattr(user, "is_authenticated", False):
        return set()
    cached = getattr(user, "_permission_codes", None)
    if cached is not None:
        return cached
    codes = None
    from django.conf import settings

    # Cross-request caching only outside the test suite: a test that changes a
    # role and immediately makes a request must always see the new permissions.
    if not settings.TESTING and getattr(user, "pk", None):
        from django.core.cache import cache

        from core.cache import permission_cache_key

        stored = cache.get(permission_cache_key(user))
        if stored is not None:
            codes = set(stored)
    earliest_expiry = None
    if codes is None:
        codes, earliest_expiry = _compute_permission_codes(user)
    if not settings.TESTING and getattr(user, "pk", None):
        from django.core.cache import cache
        from django.utils import timezone

        from core.cache import permission_cache_key

        timeout = getattr(settings, "CACHE_TTL_PERMISSIONS", 300)
        bounds = _permission_change_bounds(user)
        if earliest_expiry is not None:
            bounds.append(earliest_expiry)
        now = timezone.now()
        for bound in bounds:
            remaining = int((bound - now).total_seconds())
            if remaining > 0:
                timeout = min(timeout, remaining)
        cache.set(
            permission_cache_key(user),
            sorted(codes),
            max(1, timeout),
        )
    user._permission_codes = codes
    return codes


def user_has_code(user, code):
    """True when the user holds the permission code."""
    if not getattr(user, "is_authenticated", False):
        return False
    if user.is_superuser:
        return True
    return code in permission_codes_for(user)


def user_has_any_code(user, codes):
    return any(user_has_code(user, code) for code in codes)


def permission_required_code(*codes):
    """Allow the view only when the user holds at least one of the codes.

    Deny by default. A denial is written to the audit log.
    """

    def deco(view):
        @wraps(view)
        @login_required
        def wrapper(request, *args, **kwargs):
            user = request.user
            if user_has_any_code(user, codes):
                return view(request, *args, **kwargs)
            from core.audit import log_permission_denied

            log_permission_denied(request, codes)
            from core.roles import DEFAULT_ROLES

            roles = [
                role["name"]
                for role in DEFAULT_ROLES
                if set(codes) & set(role.get("permissions", []))
            ]
            if roles:
                named = " or ".join(roles[:2])
                hint = f"Ask your school administrator to give you the {named} role."
            else:
                hint = "Ask your school administrator for access."
            raise PermissionDenied(
                "Access problem: you do not have permission (PERM-DENIED). " + hint
            )

        return wrapper

    return deco


def module_required(*module_codes):
    """Hide a view when the institution has switched the module off."""

    def deco(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            from core.modules import is_enabled

            institution = getattr(request, "institution", None)
            for code in module_codes:
                if is_enabled(code, institution):
                    return view(request, *args, **kwargs)
            raise Http404("This module is not switched on for your institution.")

        return wrapper

    return deco
