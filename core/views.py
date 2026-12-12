"""Screens for the foundation: settings, roles, notifications and the audit log."""

import csv
import hashlib
import json
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from core.access import user_has_code
from core.audit import log_action
from core.models import (
    AuditEntry,
    Department,
    Institution,
    Notification,
    Role,
    RolePermission,
    SensitiveViewLog,
)
from core.modules import ALL_MODULES, is_enabled, set_module
from core.permission_overrides import (
    MIN_REASON,
    PROTECTED_MIN_REASON,
    SEGREGATION_RULES,
    add_extra_role,
    available_roles,
    bulk_apply,
    bulk_preview,
    can_manage_account,
    custom_permission_report,
    describe_permissions,
    expire_overrides,
    extra_role_badge,
    extra_roles_for_account,
    grouped_catalogue,
    is_protected,
    preview_change,
    remove_all_extra_access,
    remove_extra_role,
    reset_overrides,
    set_override,
    set_primary_role,
    soon_expiring_extra_roles,
    soon_expiring_overrides,
    validate_role_grant,
)
from core.permissions import PERMISSIONS
from core.roles import LEGACY_ROLE_MAP, ensure_permissions, ensure_roles
from core.search import search_groups
from core.status import upload_storage_warning
from core.terminology import terminology_for

PERM_CATEGORIES = []
for _code, _desc, _cat in PERMISSIONS:
    if _cat not in PERM_CATEGORIES:
        PERM_CATEGORIES.append(_cat)


# The small, shared shell the worker keeps on the device. Static URLs are
# resolved at request time so a collected (hashed) build is used in production.
SHELL_FILES = (
    "css/tokens.css",
    "css/app.css",
    "css/public.css",
    "css/navigation.css",
    "css/components.css",
    "js/app.js",
    "js/components.js",
    "js/landing.js",
    "js/error-handling.js",
    "js/offline-snapshot.js",
    "js/prepaint.js",
    "js/navigation.js",
    "js/command-palette.js",
)
SHELL_ROUTES = ("/errors/catalogue.js", "/offline/")


def _service_worker_shell():
    """Return the precache list, using static() for every bundled asset."""
    return [static(name) for name in SHELL_FILES] + list(SHELL_ROUTES)


def _shell_cache_name(urls):
    """Derive a stable cache name from the resolved URLs and file contents."""
    digest = hashlib.sha256()
    prefix = str(settings.STATIC_URL)
    for url in urls:
        digest.update(url.encode("utf-8"))
        plain = url.split("?", 1)[0].split("#", 1)[0]
        if prefix and plain.startswith(prefix):
            source = Path(settings.BASE_DIR) / "static" / plain[len(prefix):]
            try:
                digest.update(source.read_bytes())
            except OSError:  # hashed build names have no source file on disk
                pass
    return "vanpere-shell-v2-" + digest.hexdigest()[:12]


def service_worker(request):
    """Serve the worker from the site root so it can control every page."""
    path = Path(settings.BASE_DIR) / "static" / "js" / "sw.js"
    try:
        body = path.read_text(encoding="utf-8")
    except OSError:  # a source checkout without the file must not 500
        body = "/* service worker unavailable */\n"
    urls = _service_worker_shell()
    body = body.replace("__CACHE__", _shell_cache_name(urls))
    body = body.replace("__SHELL__", json.dumps(urls))
    response = HttpResponse(body, content_type="application/javascript")
    response["Cache-Control"] = "no-cache"
    response["Service-Worker-Allowed"] = "/"
    return response


def offline(request):
    """The small page the service worker shows when the network is gone."""
    response = render(request, "offline.html")
    response["Cache-Control"] = "public, max-age=3600"
    return response


def billing_contact(request):
    """Billing contact details, reachable even when an institution is suspended."""
    return render(request, "errors/billing_contact.html")


def system_status(request):
    """Public, read-only system status. Never exposes tenant data or secrets."""
    from core.status import system_status_snapshot

    response = render(request, "status.html", system_status_snapshot())
    response["Cache-Control"] = "no-store"
    return response


@login_required
def help_center(request):
    """Role-aware help. Links are resolved safely so disabled modules cannot break it."""
    from core.help import GUIDES, guide_for

    key = guide_for(request.user)
    guide = GUIDES[key]
    tasks = []
    for label, url_name in guide["tasks"]:
        try:
            url = reverse(url_name)
        except Exception:
            continue
        tasks.append({"label": label, "url": url})
    return render(
        request,
        "help.html",
        {
            "guide": guide,
            "tasks": tasks,
            "help_key": key,
        },
    )


def _require(request, code):
    """Stop the request unless the user holds the permission code."""
    if not user_has_code(request.user, code):
        raise PermissionDenied("Your role does not allow this page.")


def _institution(request):
    inst = getattr(request, "institution", None)
    if inst is None:
        inst = Institution.objects.filter(slug="default").first()
    return inst


# ---------- institution settings ----------
@login_required
def settings_view(request):
    """Details, branding and the module switches for this institution."""
    _require(request, "admin.manage_settings")
    inst = _institution(request)
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action == "details":
            inst.name = request.POST.get("name", inst.name)[:200]
            inst.tagline = request.POST.get("tagline", inst.tagline)[:200]
            inst.about = request.POST.get("about", inst.about)[:600]
            inst.website = request.POST.get("website", inst.website)[:200]
            inst.currency = request.POST.get("currency", inst.currency)[:10]
            inst.timezone = request.POST.get("timezone", inst.timezone)[:64]
            inst.language = request.POST.get("language", inst.language)[:10]
            inst.address = request.POST.get("address", "")[:2000]
            inst.contact_email = request.POST.get("contact_email", "")[:200]
            inst.contact_phone = request.POST.get("contact_phone", "")[:30]
            inst.save()
            log_action(request.user, "institution.updated", inst, request=request)
            messages.success(request, "Institution details saved.")
            return redirect("institution_settings")
        if action == "branding":
            _require(request, "admin.manage_branding")
            from core.logo import remove_logo, save_logo

            if request.POST.get("remove_logo"):
                remove_logo(inst)
                log_action(request.user, "institution.logo_removed", inst,
                           request=request)
                messages.success(request, "The logo was removed.")
                return redirect("institution_settings")
            inst.primary_color = request.POST.get("primary_color", inst.primary_color)[:20]
            inst.accent_color = request.POST.get("accent_color", inst.accent_color)[:20]
            inst.save(update_fields=["primary_color", "accent_color"])
            upload = request.FILES.get("logo")
            if upload is not None:
                try:
                    save_logo(inst, upload)
                except ValidationError as exc:
                    for problem in exc.messages:
                        messages.error(request, problem)
                    return redirect("institution_settings")
            log_action(request.user, "institution.branding_updated", inst,
                       after={"primary_color": inst.primary_color,
                              "accent_color": inst.accent_color,
                              "logo": bool(inst.logo)},
                       request=request)
            messages.success(request, "Branding saved.")
            return redirect("institution_settings")
        if action == "vat":
            inst.vat_status = request.POST.get("vat_status", inst.vat_status)[:20]
            inst.vat_number = request.POST.get("vat_number", "")[:40]
            inst.bp_number = request.POST.get("bp_number", "")[:40]
            inst.vat_address = request.POST.get("vat_address", "")[:2000]
            inst.base_currency = request.POST.get(
                "base_currency", inst.base_currency)[:10]
            inst.save(update_fields=[
                "vat_status", "vat_number", "bp_number", "vat_address",
                "base_currency"])
            log_action(request.user, "institution.vat_updated", inst,
                       after={"vat_status": inst.vat_status,
                              "vat_number": inst.vat_number,
                              "bp_number": inst.bp_number},
                       request=request)
            messages.success(request, "VAT settings saved.")
            return redirect("institution_settings")
        if action == "registration":
            from accounts.registration import STAFF_POSITIONS

            inst.public_page_enabled = (
                request.POST.get("public_page_enabled") == "on"
            )
            inst.show_register_button = (
                request.POST.get("show_register_button") == "on"
            )
            inst.public_registration = (
                request.POST.get("public_registration") == "on"
            )
            chosen = set(request.POST.getlist("staff_positions"))
            inst.staff_positions = [
                code for code in STAFF_POSITIONS if code in chosen
            ]
            inst.save(update_fields=[
                "public_page_enabled",
                "show_register_button",
                "public_registration",
                "staff_positions",
            ])
            log_action(
                request.user,
                "institution.registration_updated",
                inst,
                after={
                    "public_page_enabled": inst.public_page_enabled,
                    "show_register_button": inst.show_register_button,
                    "public_registration": inst.public_registration,
                    "staff_positions": inst.staff_positions,
                },
                request=request,
            )
            messages.success(request, "Public page and registration settings saved.")
            return redirect("institution_settings")
        if action == "module":
            code = request.POST.get("code", "")
            if code in ALL_MODULES:
                on = request.POST.get("enabled") == "on"
                set_module(inst, code, on)
                log_action(request.user, "institution.module_changed", inst,
                           after={"code": code, "enabled": on}, request=request)
                messages.success(request, f"{code} switched {'on' if on else 'off'}.")
                return redirect("institution_settings")
        if action == "seed_roles":
            ensure_permissions()
            ensure_roles(inst)
            log_action(request.user, "institution.roles_seeded", inst, request=request)
            messages.success(request, "Default roles restored.")
            return redirect("institution_settings")
        if action == "terminology":
            from core.terminology import preset_labels, save_terminology

            preset = request.POST.get("preset", "")
            labels = preset_labels(preset, inst.type) or {}
            labels.update({
                field: request.POST.get(field, "")
                for field, _label in terminology_fields()
            })
            _record, changed = save_terminology(inst, labels)
            log_action(request.user, "institution.terminology_updated", inst,
                       after={"changed": changed}, request=request)
            messages.success(request, "The words this institution uses were saved.")
            return redirect("institution_settings")
        if action == "numbering":
            from core.numbering import save_format

            kind = request.POST.get("kind", "")
            try:
                save_format(
                    inst, kind,
                    prefix=request.POST.get("prefix", ""),
                    include_year=request.POST.get("include_year") == "on",
                    padding=request.POST.get("padding", ""),
                    next_value=request.POST.get("next", ""),
                    year_digits=request.POST.get("year_digits") or None,
                    separator=request.POST.get("separator"),
                    check_mode=request.POST.get("check_mode") or None,
                    check_letter=request.POST.get("check_letter", ""),
                    include_programme=request.POST.get("include_programme"),
                    include_department=request.POST.get("include_department"),
                    reset_yearly=request.POST.get("reset_yearly"),
                    start_number=request.POST.get("start_number") or None,
                    actor=request.user,
                    reason=request.POST.get("reason", ""),
                    request=request,
                )
            except ValidationError as exc:
                for problem in exc.messages:
                    messages.error(request, problem)
                return redirect("institution_settings")
            messages.success(request, f"{kind.title()} number format saved.")
            return redirect("institution_settings")
    switches = []
    for code in ALL_MODULES:
        switches.append({"code": code, "on": is_enabled(code, inst)})
    terms = terminology_for(inst)
    term_fields = [
        {"field": field, "label": label, "value": terms.get(field, "")}
        for field, label in terminology_fields()
    ]
    from accounts.registration import POSITION_ORDER, STAFF_POSITIONS

    chosen_positions = set(inst.staff_positions or [])
    staff_position_choices = [
        {
            "code": code,
            "label": STAFF_POSITIONS[code].label,
            "checked": code in chosen_positions,
        }
        for code in POSITION_ORDER
    ]
    from core.numbering import formats_for

    number_formats = formats_for(inst)
    return render(request, "core/institution_settings.html", {
        "inst": inst,
        "switches": switches,
        "modules": ALL_MODULES,
        "terms": terms,
        "term_fields": term_fields,
        "staff_position_choices": staff_position_choices,
        "number_formats": number_formats,
        "vat_status_choices": Institution.VatStatus.choices,
        "can_brand": user_has_code(request.user, "admin.manage_branding"),
        "storage_warning": upload_storage_warning(),
        "institution_login_url": request.build_absolute_uri(
            reverse("institution_login", args=[inst.slug])
        ),
    })


# ---------- numbering ----------
@login_required
def numbering_settings(request):
    """The dedicated student, staff and applicant number settings screen.

    The format is stored per institution and the last issued number per
    institution, kind and year, so one institution's sequence can never move
    another's. Changing a format only affects numbers issued from then on.
    """
    _require(request, "admin.manage_settings")
    inst = _institution(request)
    if request.method == "POST":
        action = request.POST.get("action", "format")
        kind = request.POST.get("kind", "")
        try:
            if action == "override":
                from core.numbering import manual_override

                manual_override(
                    inst, kind,
                    request.POST.get("current", ""),
                    request.POST.get("number", ""),
                    actor=request.user, request=request)
                messages.success(
                    request, "The number was changed and the change was logged.")
            else:
                from core.numbering import save_format

                save_format(
                    inst, kind,
                    prefix=request.POST.get("prefix", ""),
                    include_year=request.POST.get("include_year") == "on",
                    padding=request.POST.get("padding", ""),
                    next_value=request.POST.get("next", ""),
                    year_digits=request.POST.get("year_digits") or None,
                    separator=request.POST.get("separator"),
                    include_programme=request.POST.get("include_programme"),
                    include_department=request.POST.get("include_department"),
                    check_mode=request.POST.get("check_mode") or None,
                    check_letter=request.POST.get("check_letter", ""),
                    reset_yearly=request.POST.get("reset_yearly"),
                    start_number=request.POST.get("start_number") or None,
                    actor=request.user,
                    reason=request.POST.get("reason", ""),
                    request=request,
                )
                messages.success(
                    request, f"{kind.title()} number format saved. Existing "
                             "numbers were not changed.")
        except ValidationError as exc:
            for problem in exc.messages:
                messages.error(request, problem)
        return redirect("numbering_settings")

    from core.models import NumberFormat, NumberFormatChange
    from core.numbering import formats_for

    return render(request, "core/numbering_settings.html", {
        "inst": inst,
        "formats": formats_for(inst),
        "kinds": [{"code": code, "label": label}
                  for code, label in NumberFormat.Kind.choices],
        "separator_choices": [
            ("", "None"), ("-", "Hyphen"), ("/", "Slash")],
        "check_choices": [
            ("none", "No check letter"),
            ("fixed", "Fixed final letter"),
            ("calculated", "Calculated check letter"),
        ],
        "changes": NumberFormatChange.all_objects.filter(
            institution=inst).select_related("actor")[:20],
    })


def terminology_fields():
    from core.terminology import FIELDS

    return FIELDS


# ---------- roles and permissions ----------
def _can_manage_roles(request):
    return user_has_code(request.user, "admin.manage_roles")


def _can_manage_permissions(request):
    return user_has_code(request.user, "admin.manage_permissions")


def _account_rows(request, inst):
    """The individual-account tab: searchable, filtered, paginated users."""
    query = " ".join(request.GET.get("q", "").split())
    role_id = (request.GET.get("role") or "").strip()
    department_id = (request.GET.get("department") or "").strip()
    custom_only = request.GET.get("custom") == "1"
    now = timezone.now()

    accounts = User.tenant_objects.for_institution(inst).select_related(
        "primary_role", "staff_profile"
    )
    if query:
        accounts = accounts.filter(
            Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(email__icontains=query)
        )
    if role_id.isdigit():
        role = Role.objects.filter(pk=role_id, institution=inst).first()
        legacy_codes = []
        if role is not None:
            legacy_codes = [
                legacy
                for legacy, code in LEGACY_ROLE_MAP.items()
                if code == role.code
            ]
        accounts = accounts.filter(
            Q(primary_role_id=role_id)
            | Q(role__in=legacy_codes)
            | Q(extra_roles__pk=role_id)
        )
    if department_id.isdigit():
        accounts = accounts.filter(staff_profile__departments__pk=department_id)
    accounts = accounts.annotate(
        override_count=Count(
            "permission_overrides",
            filter=Q(permission_overrides__institution=inst),
            distinct=True,
        ),
        active_override_count=Count(
            "permission_overrides",
            filter=Q(permission_overrides__institution=inst)
            & (Q(permission_overrides__expires_at__isnull=True)
               | Q(permission_overrides__expires_at__gt=now)),
            distinct=True,
        ),
        extra_role_count=Count(
            "extra_roles",
            filter=Q(extra_roles__institution=inst),
            distinct=True,
        ),
    )
    if custom_only:
        accounts = accounts.filter(
            Q(override_count__gt=0) | Q(extra_role_count__gt=0)
        )
    accounts = accounts.order_by("first_name", "last_name", "username").distinct()
    page = Paginator(accounts, 20).get_page(request.GET.get("page"))
    for account in page:
        account.display_role = (
            account.primary_role.name
            if account.primary_role_id
            else account.get_role_display()
        )
        profile = getattr(account, "staff_profile", None)
        account.department_names = (
            ", ".join(profile.departments.values_list("name", flat=True))
            if profile is not None
            else ""
        )
        extra_entries = extra_roles_for_account(account, now=now)
        account.extra_role_entries = extra_entries
        account.active_extra_role_count = sum(
            1 for entry in extra_entries if entry["active"]
        )
        account.custom_count = account.override_count + len(extra_entries)
        account.custom_access_count = (
            account.active_override_count + account.active_extra_role_count
        )
    return page, query, role_id, department_id, custom_only


@login_required
def role_list(request):
    """Roles, the permission matrix, and the individual-account tab."""
    if not (_can_manage_roles(request) or _can_manage_permissions(request)):
        raise PermissionDenied("Your role does not allow this page.")
    inst = _institution(request)
    ensure_permissions()
    can_roles = _can_manage_roles(request)
    can_permissions = _can_manage_permissions(request)
    tab = request.GET.get("tab", "roles")
    if tab == "accounts" and not can_permissions:
        tab = "roles"

    roles = list(Role.objects.filter(institution=inst).prefetch_related("role_permissions"))
    for role in roles:
        role.held_codes = set(role.role_permissions.values_list("permission__code", flat=True))
        role.held_count = len(role.held_codes)
    categories = []
    for code, desc, cat in PERMISSIONS:
        for entry in categories:
            if entry["name"] == cat:
                entry["perms"].append((code, desc))
                break
        else:
            categories.append({"name": cat, "perms": [(code, desc)]})

    context = {
        "inst": inst,
        "roles": roles,
        "categories": categories,
        "tab": tab,
        "can_manage_roles": can_roles,
        "can_manage_permissions": can_permissions,
    }
    if tab == "accounts":
        page, query, role_id, department_id, custom_only = _account_rows(request, inst)
        context.update({
            "accounts_page": page,
            "query": query,
            "current_role": role_id,
            "current_department": department_id,
            "custom_only": custom_only,
            "departments": Department.all_objects.filter(institution=inst).order_by("name"),
            "roles_filter": roles,
            "now": timezone.now(),
        })
    return render(request, "core/role_list.html", context)


@login_required
def role_matrix(request):
    """Save the permission matrix."""
    _require(request, "admin.manage_roles")
    inst = _institution(request)
    if request.method == "POST":
        from core.models import Permission

        perms = {p.code: p for p in Permission.objects.all()}
        changed = 0
        for role in Role.objects.filter(institution=inst):
            for code in perms:
                wanted = request.POST.get(f"p_{role.pk}_{code}") == "on"
                existing = RolePermission.objects.filter(
                    role=role, permission=perms[code]
                ).exists()
                if wanted and not existing:
                    RolePermission.objects.create(role=role, permission=perms[code])
                    changed += 1
                elif not wanted and existing:
                    RolePermission.objects.filter(role=role, permission=perms[code]).delete()
                    changed += 1
        log_action(request.user, "roles.matrix_saved", inst,
                   after={"changes": changed}, request=request)
        messages.success(request, f"Permissions saved ({changed} change{'s' if changed != 1 else ''}).")
        return redirect("role_list")
    return redirect("role_list")


@login_required
def role_create(request):
    """Add a role of this institution."""
    _require(request, "admin.manage_roles")
    inst = _institution(request)
    if request.method == "POST":
        name = request.POST.get("name", "").strip()[:80]
        code = request.POST.get("code", "").strip()[:60]
        if not name:
            messages.error(request, "Give the role a name.")
        elif Role.objects.filter(institution=inst, code=code).exists():
            messages.error(request, f"The code '{code}' is already used.")
        else:
            role = Role.objects.create(
                institution=inst, name=name, code=code,
                description=request.POST.get("description", "")[:200],
            )
            log_action(request.user, "role.created", role, request=request)
            messages.success(request, f"Role {role.name} added.")
            return redirect("role_list")
    return render(request, "core/role_form.html", {"inst": inst})


@login_required
def role_detail(request, pk):
    """Rename a role or change its description."""
    _require(request, "admin.manage_roles")
    inst = _institution(request)
    role = get_object_or_404(Role, pk=pk, institution=inst)
    if request.method == "POST":
        role.name = request.POST.get("name", role.name)[:80]
        role.description = request.POST.get("description", role.description)[:200]
        role.save(update_fields=["name", "description"])
        log_action(request.user, "role.updated", role, request=request)
        messages.success(request, "Role saved.")
        return redirect("role_list")
    return render(request, "core/role_form.html", {"inst": inst, "role": role})


@login_required
def role_delete(request, pk):
    """Remove a role that is not one of the built-in ones."""
    _require(request, "admin.manage_roles")
    inst = _institution(request)
    role = get_object_or_404(Role, pk=pk, institution=inst)
    if role.is_system:
        messages.error(request, "Built-in roles cannot be deleted.")
        return redirect("role_list")
    if request.method == "POST":
        log_action(request.user, "role.deleted", role, request=request)
        role.delete()
        messages.success(request, "Role removed.")
        return redirect("role_list")
    return render(request, "core/confirm_delete.html", {
        "inst": inst, "title": f"Remove the role {role.name}?",
        "detail": "Nobody will hold this role afterwards.",
        "cancel": reverse("role_list"),
    })


# ---------- individual account permissions ----------


def _permission_target(request, pk):
    inst = _institution(request)
    return get_object_or_404(User.tenant_objects.for_institution(inst), pk=pk)


def _flatten(description):
    return [
        entry
        for group in description["groups"]
        for entry in group["permissions"]
    ]


def _changes_from_post(request, target, description):
    """Read the three-state selects into proposed changes.

    A select that still matches the stored state is left out, so pressing Save
    writes only what actually changed. Every proposed change goes through the
    same preview and safeguards as the service layer.
    """
    reason = (request.POST.get("reason") or "").strip()
    confirm = request.POST.get("confirm_sensitive") in {"on", "1", "true", "yes"}
    sod_ack = (request.POST.get("sod_ack") or "").strip()
    changes = []
    for entry in _flatten(description):
        code = entry["code"]
        desired = request.POST.get(f"state_{code}")
        if desired not in {"role", "allow", "block"}:
            continue
        if desired == entry["state"]:
            continue
        effect = {"allow": "grant", "block": "deny", "role": None}[desired]
        expiry = request.POST.get(f"expires_{code}") or None
        changes.append(
            preview_change(
                request.user,
                target,
                code,
                effect,
                reason,
                expires_at=expiry,
                confirm_sensitive=confirm,
                sod_ack=sod_ack,
            )
        )
    return changes, reason, confirm, sod_ack


def _apply_changes(request, changes, reason, confirm, sod_ack=""):
    applied = 0
    errors = []
    for change in changes:
        if change.get("error"):
            errors.append(f"{change['description']}: {change['error']}")
            continue
        try:
            set_override(
                request.user,
                change["target"],
                change["code"],
                change["effect"],
                reason,
                expires_at=change.get("expires_at"),
                confirm_sensitive=confirm,
                sod_ack=sod_ack,
                request=request,
            )
        except ValidationError as exc:
            errors.append(f"{change['description']}: {'; '.join(exc.messages)}")
        else:
            applied += 1
    return applied, errors


def _profile_photo_url(user):
    try:
        photo = user.preferences.profile_photo
    except Exception:
        return ""
    return photo.url if photo else ""


def _initials_for(user):
    name = user.get_full_name() or user.username or "?"
    parts = [part for part in name.replace(".", " ").split() if part]
    return "".join(part[0] for part in parts[:2]).upper()[:2] or "?"


def _role_from_post(request, target):
    role_id = (request.POST.get("role") or "").strip()
    if not role_id.isdigit():
        return None
    return Role.all_objects.filter(
        pk=role_id, institution_id=target.institution_id
    ).first()


def _access_context(request, target, allowed):
    description = describe_permissions(target)
    extra_roles = extra_roles_for_account(target)
    for entry in extra_roles:
        entry["badge"] = extra_role_badge(entry)
    held_ids = {entry["role"].pk for entry in extra_roles}
    if target.primary_role_id:
        held_ids.add(target.primary_role_id)
    picker_roles = available_roles(request.user, target, exclude_ids=held_ids)
    primary_roles = available_roles(request.user, target)
    for role in primary_roles:
        role.is_current = role.pk == target.primary_role_id
    return {
        "target": target,
        "description": description,
        "groups": description["groups"],
        "additions": description["additions"],
        "removals": description["removals"],
        "min_reason": MIN_REASON,
        "protected_min_reason": PROTECTED_MIN_REASON,
        "can_manage": allowed,
        "extra_roles": extra_roles,
        "active_extra_role_count": sum(
            1 for entry in extra_roles if entry["active"]
        ),
        "picker_roles": picker_roles,
        "primary_roles": primary_roles,
        "sod_rules": SEGREGATION_RULES,
        "sod_ack_phrase": "I understand",
        "profile_photo_url": _profile_photo_url(target),
        "initials": _initials_for(target),
        "has_protected_override": any(
            entry["override"] is not None
            and not entry["expired"]
            and is_protected(entry["code"])
            for entry in _flatten(description)
        ),
        "role_form": {
            "role_id": "",
            "reason": "",
            "starts_at": "",
            "expires_at": "",
            "confirm_sensitive": False,
            "sod_ack": "",
        },
    }


@login_required
def user_permissions(request, pk):
    """One account's roles and permissions, with every change explained."""
    _require(request, "admin.manage_permissions")
    target = _permission_target(request, pk)
    allowed, message = can_manage_account(request.user, target)
    if not allowed:
        raise PermissionDenied(message)

    context = _access_context(request, target, allowed)

    if request.method == "POST":
        action = request.POST.get("action", "preview")
        reason = (request.POST.get("reason") or "").strip()
        confirm = request.POST.get("confirm_sensitive") in {"on", "1", "true", "yes"}
        sod_ack = (request.POST.get("sod_ack") or "").strip()

        if action in {"preview_role", "add_role"}:
            role = _role_from_post(request, target)
            context["role_form"] = {
                "role_id": request.POST.get("role", ""),
                "reason": reason,
                "starts_at": request.POST.get("starts_at", ""),
                "expires_at": request.POST.get("expires_at", ""),
                "confirm_sensitive": confirm,
                "sod_ack": sod_ack,
            }
            try:
                checked = validate_role_grant(
                    request.user,
                    target,
                    role,
                    reason,
                    starts_at=request.POST.get("starts_at") or None,
                    expires_at=request.POST.get("expires_at") or None,
                    confirm_sensitive=confirm,
                    sod_ack=sod_ack,
                )
            except ValidationError as exc:
                for text in exc.messages:
                    messages.error(request, text)
            else:
                if action == "preview_role":
                    context["role_preview"] = {
                        **checked,
                        "warnings": checked["sod_warnings"],
                    }
                else:
                    add_extra_role(
                        request.user,
                        target,
                        role,
                        reason,
                        starts_at=request.POST.get("starts_at") or None,
                        expires_at=request.POST.get("expires_at") or None,
                        confirm_sensitive=confirm,
                        sod_ack=sod_ack,
                        request=request,
                    )
                    messages.success(
                        request,
                        f"Added the {role.name} role for this account only.",
                    )
                    return redirect("user_permissions", pk=target.pk)
            context.update(
                _access_context(request, target, allowed)
            )
            context["role_form"] = {
                "role_id": request.POST.get("role", ""),
                "reason": reason,
                "starts_at": request.POST.get("starts_at", ""),
                "expires_at": request.POST.get("expires_at", ""),
                "confirm_sensitive": confirm,
                "sod_ack": sod_ack,
            }

        elif action == "remove_role":
            role = _role_from_post(request, target)
            try:
                remove_extra_role(
                    request.user,
                    target,
                    role,
                    reason,
                    confirm_sensitive=confirm,
                    request=request,
                )
            except ValidationError as exc:
                for text in exc.messages:
                    messages.error(request, text)
                context.update(_access_context(request, target, allowed))
            else:
                messages.success(request, "Extra role removed.")
                return redirect("user_permissions", pk=target.pk)

        elif action == "set_primary":
            role = _role_from_post(request, target)
            try:
                set_primary_role(
                    request.user,
                    target,
                    role,
                    reason,
                    confirm_sensitive=confirm,
                    sod_ack=sod_ack,
                    request=request,
                )
            except ValidationError as exc:
                for text in exc.messages:
                    messages.error(request, text)
                context.update(_access_context(request, target, allowed))
            else:
                messages.success(request, "Main role changed for this account.")
                return redirect("user_permissions", pk=target.pk)

        elif action == "remove_all":
            try:
                removed = remove_all_extra_access(
                    request.user,
                    target,
                    reason,
                    confirm_sensitive=confirm,
                    request=request,
                )
            except ValidationError as exc:
                for text in exc.messages:
                    messages.error(request, text)
                context.update(_access_context(request, target, allowed))
            else:
                messages.success(
                    request,
                    "Removed all extra access "
                    f"({removed['roles']} role{'s' if removed['roles'] != 1 else ''}, "
                    f"{removed['permissions']} permission change"
                    f"{'s' if removed['permissions'] != 1 else ''}).",
                )
                return redirect("user_permissions", pk=target.pk)

        elif action == "reset":
            if context["has_protected_override"] and not confirm:
                messages.error(
                    request,
                    "This account has protected permissions. Confirm the reset before saving.",
                )
            else:
                try:
                    removed = reset_overrides(
                        request.user,
                        target,
                        reason,
                        confirm_sensitive=confirm,
                        request=request,
                    )
                except ValidationError as exc:
                    messages.error(request, " ".join(exc.messages))
                else:
                    messages.success(
                        request,
                        f"Reset to role defaults ({removed} override"
                        f"{'s' if removed != 1 else ''} removed).",
                    )
                    return redirect("user_permissions", pk=target.pk)
            context.update(_access_context(request, target, allowed))

        else:
            changes, reason, confirm, sod_ack = _changes_from_post(
                request, target, context["description"]
            )
            if not changes:
                messages.info(request, "Nothing changed yet.")
            elif action == "apply":
                applied, errors = _apply_changes(
                    request, changes, reason, confirm, sod_ack
                )
                for error in errors:
                    messages.error(request, error)
                if applied:
                    messages.success(
                        request,
                        f"Saved {applied} permission change"
                        f"{'s' if applied != 1 else ''}.",
                    )
                    return redirect("user_permissions", pk=target.pk)
            else:
                context["preview"] = changes
                context["preview_errors"] = [row for row in changes if row["error"]]
                context["posted_reason"] = reason
                context["confirm_sensitive"] = confirm
                context["sod_ack"] = sod_ack
                for entry in _flatten(context["description"]):
                    entry["selected"] = request.POST.get(
                        f"state_{entry['code']}", entry["state"]
                    )
                    entry["posted_expiry"] = request.POST.get(
                        f"expires_{entry['code']}", ""
                    )

    for entry in _flatten(context["description"]):
        entry.setdefault("selected", entry["state"])
        entry.setdefault("posted_expiry", "")
    return render(request, "core/user_permissions.html", context)


def _bulk_targets(request, inst):
    ids = []
    for value in request.GET.getlist("ids") + request.POST.getlist("users"):
        ids.extend(part for part in str(value).split(",") if part.strip().isdigit())
    if not ids:
        return []
    return list(
        User.tenant_objects.for_institution(inst)
        .filter(pk__in=ids)
        .select_related("primary_role")
        .order_by("first_name", "last_name", "username")
    )


@login_required
def permission_bulk(request):
    """Grant or block one permission for several accounts in one go."""
    _require(request, "admin.manage_permissions")
    inst = _institution(request)
    targets = _bulk_targets(request, inst)
    grouped = grouped_catalogue()
    code = (request.POST.get("code") or request.GET.get("code") or "").strip()
    effect = request.POST.get("effect") or "grant"
    reason = (request.POST.get("reason") or "").strip()
    expiry = request.POST.get("expires_at") or None
    confirm = request.POST.get("confirm_sensitive") in {"on", "1", "true", "yes"}
    context = {
        "inst": inst,
        "targets": targets,
        "grouped": grouped,
        "selected_code": code,
        "selected_effect": effect,
        "reason": reason,
        "expires_at": request.POST.get("expires_at", ""),
        "confirm_sensitive": confirm,
        "min_reason": MIN_REASON,
        "protected_min_reason": PROTECTED_MIN_REASON,
        "preview": None,
        "applied": None,
    }

    if request.method == "POST" and targets:
        action = request.POST.get("action", "preview")
        error_message = ""
        if not code:
            error_message = "Choose the permission to change."
        elif not reason:
            error_message = "Give a reason for the change."
        if error_message:
            messages.error(request, error_message)
        elif action == "apply":
            results = bulk_apply(
                request.user,
                targets,
                code,
                effect,
                reason,
                expires_at=expiry,
                confirm_sensitive=confirm,
                request=request,
            )
            applied = sum(
                1 for row in results
                if row.get("allowed") and row.get("changed") and not row.get("error")
            )
            context["preview"] = results
            context["applied"] = applied
            if applied:
                messages.success(
                    request,
                    f"Applied to {applied} account{'s' if applied != 1 else ''}.",
                )
            if applied < len(results):
                messages.warning(
                    request,
                    "Some accounts were skipped; the table shows why.",
                )
        else:
            context["preview"] = bulk_preview(
                request.user,
                targets,
                code,
                effect,
                reason,
                expires_at=expiry,
                confirm_sensitive=confirm,
            )
    return render(request, "core/permission_bulk.html", context)


@login_required
def my_permissions(request):
    """Read-only: what the signed-in person may do and where it comes from."""
    description = describe_permissions(request.user)
    extra_roles = extra_roles_for_account(request.user)
    for entry in extra_roles:
        entry["badge"] = extra_role_badge(entry)
    return render(request, "core/my_permissions.html", {
        "description": description,
        "groups": description["groups"],
        "additions": description["additions"],
        "removals": description["removals"],
        "extra_roles": extra_roles,
        "primary_role": getattr(request.user, "primary_role", None),
        "initials": _initials_for(request.user),
        "profile_photo_url": _profile_photo_url(request.user),
    })


@login_required
def permission_report(request):
    """People with extra access, including soon-expiring roles and overrides."""
    _require(request, "admin.manage_permissions")
    inst = _institution(request)
    if request.method == "POST" and request.POST.get("action") == "expire":
        removed = expire_overrides(institution=inst)
        messages.success(
            request,
            f"Cleared {removed} expired override{'s' if removed != 1 else ''}.",
        )
        return redirect("permission_report")
    rows = custom_permission_report(inst)
    expiring_roles = list(soon_expiring_extra_roles(inst))
    return render(request, "core/permission_report.html", {
        "inst": inst,
        "rows": rows,
        "expiring": soon_expiring_overrides(inst),
        "expiring_roles": expiring_roles,
        "soon_days": 30,
    })


def _report_row_values(row):
    return [
        row["name"],
        row["username"],
        row["email"],
        row["role"],
        ", ".join(row["departments"]),
        row["active_count"],
        ", ".join(item.permission.code for item in row["granted"]),
        ", ".join(item.permission.code for item in row["blocked"]),
        ", ".join(
            entry["role"].code for entry in row["active_extra_roles"]
        ),
        ", ".join(
            f"{entry['role'].code} until "
            f"{entry['expires_at']:%Y-%m-%d %H:%M}"
            for entry in row["active_extra_roles"]
            if entry["expires_at"] is not None
        ),
        row["expired_count"] + len(row["expired_extra_roles"]),
        row["next_expiry"].strftime("%Y-%m-%d %H:%M") if row["next_expiry"] else "",
    ]


@login_required
def permission_report_export(request, fmt):
    """Download the custom-permission report as CSV or Excel."""
    _require(request, "admin.manage_permissions")
    if fmt not in {"csv", "xlsx"}:
        raise PermissionDenied("Unknown export format.")
    inst = _institution(request)
    rows = custom_permission_report(inst)
    header = [
        "Name", "Username", "Email", "Role", "Departments", "Active overrides",
        "Allowed", "Blocked", "Extra roles", "Extra role expiries", "Expired",
        "Next expiry",
    ]
    filename = f"custom-permissions-{timezone.localdate():%Y-%m-%d}.{fmt}"
    if fmt == "csv":
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(header)
        for row in rows:
            writer.writerow(_report_row_values(row))
        return response

    from openpyxl import Workbook
    from openpyxl.styles import Font

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Extra access"
    sheet.append(header)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in rows:
        sheet.append(_report_row_values(row))
    response = HttpResponse(
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    workbook.save(response)
    return response


# ---------- notifications ----------
@login_required
def notifications(request):
    """The signed-in user's notifications."""
    rows = Notification.objects.filter(user=request.user).select_related("institution")
    unread = [n for n in rows if n.read_at is None]
    if request.method == "POST":
        from core.notifications import mark_all_read, mark_read

        if request.POST.get("action") == "read_all":
            mark_all_read(request.user)
            messages.success(request, "All notifications marked as read.")
            return redirect("notifications")
        nid = request.POST.get("notification")
        if nid:
            mark_read(request.user, nid)
            return redirect(request.POST.get("next") or "notifications")
    return render(request, "core/notifications.html", {
        "rows": list(rows)[:100], "unread": len(unread),
    })


# ---------- audit ----------
@login_required
def audit_log(request):
    """Read the audit trail. Every row is a record of somebody's action."""
    _require(request, "admin.view_audit")
    inst = _institution(request)
    action = request.GET.get("action", "")
    date_from = request.GET.get("from", "").strip()
    date_to = request.GET.get("to", "").strip()
    rows = AuditEntry.objects.filter(institution=inst)
    if action:
        rows = rows.filter(action=action)
    if date_from:
        rows = rows.filter(created__date__gte=date_from)
    if date_to:
        rows = rows.filter(created__date__lte=date_to)
    rows = rows.select_related("actor")[:300]
    actions = sorted(set(AuditEntry.objects.filter(institution=inst)
                         .values_list("action", flat=True)))
    return render(request, "core/audit_log.html", {
        "inst": inst, "rows": rows, "action": action, "actions": actions,
        "date_from": date_from, "date_to": date_to,
    })


@login_required
def audit_export(request):
    """Download the audit trail as a CSV file."""
    _require(request, "admin.view_audit")
    inst = _institution(request)
    rows = AuditEntry.objects.filter(institution=inst).select_related("actor")
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = 'attachment; filename="audit-log.csv"'
    resp.write("\ufeff")
    w = csv.writer(resp)
    w.writerow(["When", "Who", "Action", "Model", "Object", "IP"])
    for r in rows:
        w.writerow([r.created.strftime("%Y-%m-%d %H:%M"), r.actor_name, r.action,
                    r.model_name, r.object_id, r.ip_address or ""])
    return resp


@login_required
def sensitive_log(request):
    """Who opened a restricted record."""
    _require(request, "admin.view_audit")
    inst = _institution(request)
    rows = SensitiveViewLog.objects.filter(institution=inst).select_related("actor")[:300]
    return render(request, "core/sensitive_log.html", {"inst": inst, "rows": rows})

# ---------- global search ----------
@login_required
def global_search(request):
    """One search box for the records staff look up most often.

    Every result group is permission-filtered, so a bursar sees money and a
    registrar sees applications without either seeing the other's records.
    """
    _require(request, "search.global")
    query = request.GET.get("q", "").strip()
    groups = search_groups(request.user, query,
                           institution=getattr(request, "institution", None))
    return render(request, "core/search.html", {
        "query": query, "groups": groups,
        "result_count": sum(len(g["items"]) for g in groups),
    })

@login_required
def my_data_access(request):
    """Explain who can see the signed-in user's information."""
    from academics.models import GuardianLink, Student

    student = Student.objects.select_related("school_class", "programme").filter(user=request.user).first()
    guardians = []
    if student is not None:
        guardians = list(
            GuardianLink.objects.filter(student=student)
            .select_related("guardian")
            .order_by("guardian__first_name", "guardian__last_name")
        )
    return render(request, "core/my_data_access.html", {
        "student": student,
        "guardians": guardians,
    })
