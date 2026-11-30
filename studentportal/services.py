"""Reusable student portal rules."""

from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from core.modules import ALL_MODULES, enabled_modules, is_enabled
from core.notifications import notify


def feature_enabled(code, request=None):
    """True when a student-portal feature is switched on for this institution.

    The module rows are cached on the request so a dashboard that asks about
    fifteen features still reads them once.
    """
    institution = getattr(request, "institution", None)
    if institution is None:
        user = getattr(request, "user", None)
        institution = getattr(user, "institution", None)
    if request is not None and hasattr(request, "_studentportal_features"):
        return request._studentportal_features.get(code, False)
    allowed = is_enabled(code, institution)
    if request is not None:
        choices = enabled_modules(institution)
        request._studentportal_features = {
            name: name in choices for name in ALL_MODULES
        }
    return allowed


def tasks_for_student(student):
    """Active tasks aimed at this student, newest urgency first."""
    from .models import StudentTask, TaskCompletion

    done = set(
        TaskCompletion.objects.filter(student=student).values_list("task_id", flat=True))
    rows = StudentTask.objects.filter(is_active=True).filter(
        Q(audience=StudentTask.Audience.EVERYONE)
        | Q(audience=StudentTask.Audience.PROGRAMME, programme_id=student.programme_id)
        | Q(audience=StudentTask.Audience.CLASS, school_class_id=student.school_class_id)
        | Q(audience=StudentTask.Audience.STUDENT, student_id=student.pk)
    ).exclude(pk__in=done).distinct()
    order = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
    rows = list(rows)
    today = timezone.localdate()
    rows.sort(key=lambda t: (bool(t.due_date and t.due_date < today),
                             t.due_date or date.max, order.get(t.priority, 2), t.pk))
    return rows


def notify_task_recipients(task, request=None):
    """Tell every student in a task's audience about the new action."""
    from academics.models import Student
    from accounts.models import User

    from .models import StudentTask

    qs = Student.objects.all()
    if task.audience == StudentTask.Audience.PROGRAMME:
        qs = qs.filter(programme_id=task.programme_id)
    elif task.audience == StudentTask.Audience.CLASS:
        qs = qs.filter(school_class_id=task.school_class_id)
    elif task.audience == StudentTask.Audience.STUDENT:
        qs = qs.filter(pk=task.student_id)
    users = User.objects.filter(pk__in=qs.values_list("user_id", flat=True), is_active=True)[:200]
    for user in users:
        notify(user, "Action required", task.title)


def pinned_notices(user, limit=5):
    """Pinned notices first, then recent notices, newest first."""
    from academics.models import Announcement

    rows = list(Announcement.visible_to(user)[:20])
    rows.sort(key=lambda a: (not getattr(a, "is_pinned", False), -a.pk))
    return rows[:limit]


def portal_extras(request, student):
    """Small, switchable context block added to the existing home screen."""
    from .models import QuickLink

    data = {
        "action_tasks": [], "quick_links": [], "pinned_notices": [],
        "tasks_on": False, "links_on": False, "programmes_on": False,
    }
    if feature_enabled("student_tasks", request):
        data["tasks_on"] = True
        data["action_tasks"] = tasks_for_student(student)[:6]
    if feature_enabled("student_notices", request):
        data["links_on"] = True
        data["pinned_notices"] = pinned_notices(request.user)
        data["quick_links"] = list(QuickLink.objects.filter(is_active=True)[:10])
    data["programmes_on"] = feature_enabled("student_programmes", request)
    return data


def programme_rows(student):
    """Programme history grouped into the five student-facing tabs."""
    from .models import ProgrammeHistory

    history = list(
        ProgrammeHistory.objects.filter(student=student).select_related("programme")
        .order_by("-start_date", "-pk"))
    if not history:
        history = [ProgrammeHistory(
            student=student, programme=student.programme,
            state=ProgrammeHistory.State.CURRENT,
            start_date=student.created.date() if student.created else timezone.localdate())]
    grouped = defaultdict(list)
    for row in history:
        grouped[row.state].append(row)
    return grouped


def evaluation_averages(form):
    """Aggregate answers for a form without exposing who answered."""
    rows = []
    for question in form.questions.all():
        values = question.answers.exclude(rating__isnull=True).values_list("rating", flat=True)
        rating_values = list(values)
        comments = list(
            question.answers.exclude(comment="").values_list("comment", flat=True)[:20])
        rows.append({
            "question": question,
            "average": (sum(rating_values) / len(rating_values)) if rating_values else None,
            "responses": len(rating_values),
            "comments": comments,
        })
    return rows


def outstanding_evaluations(student):
    """Evaluation forms this student has not completed yet."""
    from academics.models import Enrollment

    from .models import EvaluationCompletion, EvaluationForm

    done = set(
        EvaluationCompletion.objects.filter(student=student).values_list("form_id", flat=True))
    course_ids = list(Enrollment.objects.filter(student=student).values_list(
        "course_id", flat=True).distinct())
    return list(
        EvaluationForm.objects.filter(is_active=True)
        .filter(Q(course_id__in=course_ids) | Q(course__isnull=True, lecturer__isnull=False))
        .exclude(pk__in=done).select_related("course", "lecturer", "term"))


def results_evaluation_pending(student, term_id):
    """True when the configurable rule blocks this term's results."""
    from academics.models import SchoolSettings

    if not is_enabled("student_results_gate", student.institution):
        return False
    settings_obj = SchoolSettings.get(student.institution_id)
    if not settings_obj or not getattr(settings_obj, "evaluation_results_gate", False):
        return False
    if not term_id:
        return False
    forms = outstanding_evaluations(student)
    return any(form.term_id in (None, term_id) for form in forms)


def enabled_gateways(request=None):
    """Online payment options switched on for this institution."""
    from .models import GatewayOption

    return list(GatewayOption.objects.filter(enabled=True).order_by("code"))


def detail_rows(student):
    """Current personal details shown with corrections."""
    user = student.user
    return {
        "name": " ".join(filter(None, [user.first_name, user.last_name])) or user.username,
        "id_number": getattr(student, "id_number", "") or "",
        "contact": " | ".join(filter(None, [user.email, getattr(user, "phone", "")])),
        "next_of_kin": " | ".join(filter(None, [
            student.guardian_name, student.guardian_phone])),
    }


def processing_fee(student, kind):
    """Configured fee for an official document request, never a hidden charge."""
    institution = student.institution
    fees = (getattr(institution, "settings", None) or {}).get("document_fees", {})
    value = fees.get(kind, 0)
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except Exception:
        return Decimal("0.00")


def count_books(query):
    """Tiny helper used by the learning hub template."""
    return len(query) if query is not None else 0


def aggregate_comment_count(form):
    return form.answers.exclude(comment="").count()
