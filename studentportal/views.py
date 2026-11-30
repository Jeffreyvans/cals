"""Student portal extension views.

Student pages always derive the student from the signed-in user. Staff pages
reuse the institution's existing permission codes, and every page checks the
institution's feature switch before doing any work.
"""


from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from academics.models import SchoolSettings, Student
from accounts.decorators import role_required
from core.access import permission_required_code
from core.audit import log_action, log_sensitive_view
from core.modules import is_enabled

from .forms import (
    BankReferralForm,
    DetailChangeRequestForm,
    DocumentRequestForm,
    EmergencyContactForm,
    EmploymentApplicationForm,
    EvaluationFormForm,
    EvaluationQuestionForm,
    GatewayOptionForm,
    MealEligibilityForm,
    MissingPaymentSearchForm,
    ProofOfPaymentForm,
    QuickLinkForm,
    ResidenceApplicationForm,
    ResidenceRequestForm,
    StudentTaskForm,
)
from .models import (
    BankReferral,
    ConsentChoice,
    CounsellingBooking,
    CounsellingSlot,
    DetailChangeRequest,
    DocumentRequest,
    EmergencyContact,
    EmploymentApplication,
    EvaluationCompletion,
    EvaluationForm,
    GatewayOption,
    MealEligibility,
    MissingPaymentSearch,
    ProgrammeHistory,
    ProofOfPayment,
    QuickLink,
    ResidenceApplication,
    ResidenceRequest,
    StudentTask,
    TaskCompletion,
)
from .services import (
    evaluation_averages,
    feature_enabled,
    notify_task_recipients,
    outstanding_evaluations,
    pinned_notices,
    programme_rows,
    tasks_for_student,
)

User = get_user_model()


def _student(request):
    return get_object_or_404(Student.objects.select_related("user", "programme"), user=request.user)


def _feature(request, code):
    if not feature_enabled(code, request):
        raise Http404("This feature is not switched on for your institution.")


# ---------- 1. action required ----------


@role_required("student")
def action_tasks(request):
    _feature(request, "student_tasks")
    student = _student(request)
    if request.method == "POST" and request.POST.get("action") == "complete":
        task = get_object_or_404(StudentTask, public_id=request.POST.get("task"))
        if task not in tasks_for_student(student):
            raise PermissionDenied("That task is not assigned to you.")
        completion, _created = TaskCompletion.objects.get_or_create(
            task=task, student=student, defaults={"note": request.POST.get("note", "")[:200]})
        log_action(request.user, "studentportal.task.completed", completion, request=request)
        messages.success(request, "Task marked complete. Thank you.")
        return redirect("student_tasks")
    rows = list(tasks_for_student(student))
    done = list(
        TaskCompletion.objects.filter(student=student).select_related("task")
        .order_by("-completed_at")[:20])
    log_sensitive_view(request, "StudentTask", student.pk, "action_tasks")
    return render(request, "studentportal/tasks.html", {
        "student": student, "rows": rows, "done": done,
        "today": timezone.localdate(),
    })


@permission_required_code("notices.post")
def task_manage(request):
    _feature(request, "student_tasks")
    if request.method == "POST":
        form = StudentTaskForm(request.POST)
        if form.is_valid():
            task = form.save(commit=False)
            task.created_by = request.user
            task.full_clean()
            task.save()
            notify_task_recipients(task, request)
            log_action(request.user, "studentportal.task.created", task, request=request,
                       after={"audience": task.audience, "title": task.title})
            messages.success(request, "Task published and students notified.")
            return redirect("student_task_manage")
        messages.error(request, "Please correct the errors below.")
    else:
        form = StudentTaskForm()
    return render(request, "studentportal/task_manage.html", {
        "form": form, "rows": StudentTask.objects.all()[:100],
    })


# ---------- 2. notices and quick links ----------


@role_required("student")
def student_notices(request):
    _feature(request, "student_notices")
    log_sensitive_view(request, "Announcement", request.user.pk, "student_notices")
    return render(request, "studentportal/notices.html", {
        "notices": pinned_notices(request.user, limit=50),
        "links": QuickLink.objects.filter(is_active=True),
    })


@permission_required_code("notices.post")
def quick_link_manage(request):
    _feature(request, "student_notices")
    if request.method == "POST":
        form = QuickLinkForm(request.POST, request.FILES)
        if form.is_valid():
            link = form.save()
            log_action(request.user, "studentportal.quick_link.created", link, request=request)
            messages.success(request, "Quick link saved.")
            return redirect("student_quick_links")
        messages.error(request, "Please correct the errors below.")
    else:
        form = QuickLinkForm()
    return render(request, "studentportal/quick_links.html", {
        "form": form, "rows": QuickLink.objects.all(),
    })


# ---------- 3. programmes ----------


@role_required("student")
def student_programmes(request):
    _feature(request, "student_programmes")
    student = _student(request)
    tabs = [state.value for state in ProgrammeHistory.State]
    tab = request.GET.get("tab", ProgrammeHistory.State.CURRENT)
    if tab not in tabs:
        tab = ProgrammeHistory.State.CURRENT
    grouped = programme_rows(student)
    log_sensitive_view(request, "ProgrammeHistory", student.pk, "student_programmes")
    return render(request, "studentportal/programmes.html", {
        "student": student, "tabs": tabs, "tab": tab,
        "rows": grouped.get(tab, []), "grouped": grouped,
        "finance_on": feature_enabled("finance", request),
    })


# ---------- 4. fees and payments ----------


@permission_required_code("finance.receive_payment")
def gateway_manage(request):
    _feature(request, "student_fees_extra")
    if request.method == "POST":
        form = GatewayOptionForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Payment option saved.")
            return redirect("student_gateways")
    else:
        form = GatewayOptionForm()
    return render(request, "studentportal/gateways.html", {
        "form": form, "rows": GatewayOption.objects.all(),
    })


@role_required("student")
def payment_options(request, pk):
    _feature(request, "student_fees_extra")
    from finance.models import Invoice

    from .services import enabled_gateways

    invoice = get_object_or_404(Invoice, pk=pk, student=_student(request))
    return render(request, "studentportal/payment_options.html", {
        "invoice": invoice, "gateways": enabled_gateways(request),
    })


@role_required("student")
def proof_upload(request):
    _feature(request, "student_fees_extra")
    student = _student(request)
    if request.method == "POST":
        form = ProofOfPaymentForm(request.POST, request.FILES, student=student)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.student = student
            obj.save()
            log_action(request.user, "studentportal.proof.submitted", obj, request=request,
                       after={"reference": obj.reference, "amount": str(obj.amount)})
            messages.success(request, "Proof of payment sent to the bursar.")
            return redirect("student_proof_uploads")
        messages.error(request, "Please correct the errors below.")
    else:
        form = ProofOfPaymentForm(student=student)
    return render(request, "studentportal/proof_form.html", {"form": form})


@role_required("student")
def proof_uploads(request):
    _feature(request, "student_fees_extra")
    student = _student(request)
    rows = ProofOfPayment.objects.filter(student=student).select_related("invoice", "linked_payment")
    log_sensitive_view(request, "ProofOfPayment", student.pk, "my_proof_uploads")
    return render(request, "studentportal/proof_uploads.html", {"student": student, "rows": rows})


@permission_required_code("finance.receive_payment")
def proof_queue(request):
    _feature(request, "student_fees_extra")
    rows = ProofOfPayment.objects.filter(status=ProofOfPayment.Status.PENDING).select_related(
        "student__user", "invoice")
    return render(request, "studentportal/proof_queue.html", {"rows": rows})


@permission_required_code("finance.receive_payment")
@require_POST
def proof_decide(request, token):
    """Approve or reject an upload. Approval posts exactly one ledger payment."""
    _feature(request, "student_fees_extra")
    from .workflows import decide_proof

    proof = get_object_or_404(ProofOfPayment, public_id=token)
    decision = request.POST.get("decision")
    try:
        decide_proof(proof, decision, request.user, request=request,
                     reason=request.POST.get("reason", ""),
                     invoice_id=request.POST.get("invoice") or None)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Proof of payment updated.")
    return redirect("student_proof_queue")


@role_required("student")
def missing_payment(request):
    _feature(request, "student_fees_extra")
    from .workflows import trace_missing_payment

    student = _student(request)
    result = None
    if request.method == "POST":
        form = MissingPaymentSearchForm(request.POST, student=student)
        if form.is_valid():
            result = trace_missing_payment(form.save(commit=False), student, request)
            messages.success(request, result.note or "Your search has been recorded.")
            return redirect("student_missing_payments")
        messages.error(request, "Please correct the errors below.")
    else:
        form = MissingPaymentSearchForm(student=student)
    rows = MissingPaymentSearch.objects.filter(student=student)
    log_sensitive_view(request, "MissingPaymentSearch", student.pk, "missing_payment")
    return render(request, "studentportal/missing_payment.html", {
        "form": form, "rows": rows, "result": result,
    })


@permission_required_code("finance.receive_payment")
def missing_payment_queue(request):
    _feature(request, "student_fees_extra")
    rows = MissingPaymentSearch.objects.filter(
        status__in=[MissingPaymentSearch.Status.TICKET, MissingPaymentSearch.Status.SEARCHED]
    ).select_related("student__user", "bank_line", "payment")
    return render(request, "studentportal/missing_queue.html", {"rows": rows})


@permission_required_code("finance.receive_payment")
@require_POST
def missing_payment_resolve(request, token):
    _feature(request, "student_fees_extra")
    from .workflows import resolve_missing_payment

    row = get_object_or_404(MissingPaymentSearch, public_id=token)
    try:
        resolve_missing_payment(row, request.user, request=request)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Missing payment ticket resolved.")
    return redirect("student_missing_queue")


# ---------- 5. evaluations ----------


@permission_required_code("academics.manage_courses")
def evaluation_manage(request):
    _feature(request, "student_evaluations")
    if request.method == "POST":
        form = EvaluationFormForm(request.POST)
        if form.is_valid():
            obj = form.save()
            log_action(request.user, "studentportal.evaluation.created", obj, request=request)
            messages.success(request, "Evaluation created. Add its questions next.")
            return redirect("student_evaluation_detail", token=obj.public_id)
        messages.error(request, "Please correct the errors below.")
    else:
        form = EvaluationFormForm()
    return render(request, "studentportal/evaluation_manage.html", {
        "form": form, "rows": EvaluationForm.objects.prefetch_related("questions"),
    })


@permission_required_code("academics.manage_courses")
def evaluation_detail(request, token):
    _feature(request, "student_evaluations")
    obj = get_object_or_404(EvaluationForm, public_id=token)
    if request.method == "POST":
        form = EvaluationQuestionForm(request.POST)
        if form.is_valid():
            question = form.save(commit=False)
            question.form = obj
            question.save()
            messages.success(request, "Question added.")
            return redirect("student_evaluation_detail", token=obj.public_id)
    else:
        form = EvaluationQuestionForm()
    return render(request, "studentportal/evaluation_detail.html", {
        "obj": obj, "form": form,
    })


@role_required("student")
def evaluations(request):
    _feature(request, "student_evaluations")
    student = _student(request)
    done = list(
        EvaluationCompletion.objects.filter(student=student).select_related("form")
        .order_by("-completed_at"))
    rows = outstanding_evaluations(student)
    log_sensitive_view(request, "EvaluationForm", student.pk, "student_evaluations")
    return render(request, "studentportal/evaluations.html", {
        "student": student, "rows": rows, "done": done,
    })


@role_required("student")
def evaluation_fill(request, token):
    _feature(request, "student_evaluations")
    from .workflows import submit_evaluation

    student = _student(request)
    form = get_object_or_404(EvaluationForm, public_id=token, is_active=True)
    if form.pk not in {row.pk for row in outstanding_evaluations(student)}:
        raise Http404("This evaluation is not open to you.")
    if form.closes_at and form.closes_at <= timezone.now():
        raise Http404("This evaluation has closed.")
    if request.method == "POST":
        try:
            submit_evaluation(form, student, request.POST, request=request)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        else:
            messages.success(request, "Thank you. Your evaluation has been recorded anonymously.")
            return redirect("student_evaluations")
    questions = list(form.questions.all())
    return render(request, "studentportal/evaluation_fill.html", {
        "form": form, "questions": questions,
    })


@permission_required_code("academics.view_reports")
def evaluation_results(request, token):
    _feature(request, "student_evaluations")
    obj = get_object_or_404(EvaluationForm, public_id=token)
    rows = evaluation_averages(obj)
    return render(request, "studentportal/evaluation_results.html", {
        "obj": obj, "rows": rows, "completed": obj.completions.count(),
    })


# ---------- 6. document requests ----------


@role_required("student")
def document_requests(request):
    _feature(request, "student_document_requests")
    from finance.models import Invoice

    from .workflows import create_document_request

    student = _student(request)
    if request.method == "POST":
        form = DocumentRequestForm(request.POST)
        if form.is_valid():
            create_document_request(form.save(commit=False), student, request)
            messages.success(request, "Request submitted. Track its status below.")
            return redirect("student_document_requests")
        messages.error(request, "Please correct the errors below.")
    else:
        form = DocumentRequestForm()
    rows = DocumentRequest.objects.filter(student=student).select_related("invoice")
    log_sensitive_view(request, "DocumentRequest", student.pk, "document_requests")
    return render(request, "studentportal/document_requests.html", {
        "form": form, "rows": rows, "invoices": Invoice.objects.filter(student=student)[:10],
    })


@role_required("student")
def document_request_detail(request, token):
    _feature(request, "student_document_requests")
    obj = get_object_or_404(DocumentRequest, public_id=token, student=_student(request))
    log_sensitive_view(request, "DocumentRequest", obj.pk, "document_request_detail")
    return render(request, "studentportal/document_request_detail.html", {"obj": obj})


@permission_required_code("students.view_all")
def document_request_review(request):
    _feature(request, "student_document_requests")
    rows = DocumentRequest.objects.select_related("student__user", "invoice").order_by("-created_at")
    return render(request, "studentportal/document_review.html", {"rows": rows[:200]})


@permission_required_code("students.view_all")
@require_POST
def document_request_decide(request, token):
    _feature(request, "student_document_requests")
    from .workflows import decide_document_request

    obj = get_object_or_404(DocumentRequest, public_id=token)
    try:
        decide_document_request(obj, request.POST.get("decision"), request.user,
                                request=request, reason=request.POST.get("reason", ""))
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Document request updated.")
    return redirect("student_document_review")


@role_required("student")
def document_request_pdf(request, token):
    _feature(request, "student_document_requests")
    from academics.documents import issue_document
    from academics.models import DocumentVerification
    from core.audit import log_sensitive_view

    from .documents import build_request_pdf

    obj = get_object_or_404(DocumentRequest, public_id=token, student=_student(request))
    if obj.status != DocumentRequest.Status.ISSUED:
        raise Http404("This document is not ready yet.")
    kind = {
        DocumentRequest.Kind.TRANSCRIPT: DocumentVerification.Kind.TRANSCRIPT,
        DocumentRequest.Kind.PROOF: DocumentVerification.Kind.PROOF_OF_ENROLMENT,
        DocumentRequest.Kind.CERTIFICATE: DocumentVerification.Kind.CERTIFICATE,
        DocumentRequest.Kind.CLEARANCE: DocumentVerification.Kind.CLEARANCE,
    }[obj.kind]
    document = issue_document(obj.student, kind, request.user, request=request)
    verify_url = request.build_absolute_uri(reverse("verify_document", args=[document.token]))
    pdf = build_request_pdf(obj, verify_url)
    log_sensitive_view(request, "DocumentRequest", obj.pk, "document_request_pdf")
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{obj.kind}-request.pdf"'
    return response


# ---------- 7. residence ----------


@role_required("student")
def residence(request):
    _feature(request, "student_residence")
    if not is_enabled("boarding", getattr(request, "institution", None)):
        raise Http404("Accommodation is not offered by this institution.")
    from boarding.models import Boarder

    student = _student(request)
    form = ResidenceApplicationForm()
    request_form = ResidenceRequestForm(student=student)
    action = request.POST.get("action") if request.method == "POST" else ""
    if action == "apply":
        form = ResidenceApplicationForm(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.student = student
            obj.save()
            log_action(request.user, "studentportal.residence.applied", obj, request=request)
            messages.success(request, "Accommodation application submitted.")
            return redirect("student_residence")
        messages.error(request, "Please correct the errors below.")
    elif action == "request":
        request_form = ResidenceRequestForm(request.POST, student=student)
        if request_form.is_valid():
            obj = request_form.save(commit=False)
            obj.student = student
            obj.save()
            messages.success(request, "Your request has been sent to the boarding office.")
            return redirect("student_residence")
        messages.error(request, "Please correct the errors below.")
    boarder = Boarder.objects.filter(student=student).select_related("room__hostel").first()
    applications = ResidenceApplication.objects.filter(student=student).select_related(
        "room__hostel", "hostel_preference", "invoice")
    requests = ResidenceRequest.objects.filter(student=student)
    log_sensitive_view(request, "ResidenceApplication", student.pk, "student_residence")
    return render(request, "studentportal/residence.html", {
        "student": student, "form": form, "request_form": request_form,
        "boarder": boarder, "applications": applications, "requests": requests,
        "rules": (getattr(request.institution, "settings", None) or {}).get(
            "residence_rules", ""),
    })


@permission_required_code("boarding.manage")
def residence_manage(request):
    _feature(request, "student_residence")
    from boarding.models import Room

    if request.method == "POST":
        application = get_object_or_404(ResidenceApplication, public_id=request.POST.get("application"))
        action = request.POST.get("action")
        if action == "allocate":
            room = get_object_or_404(Room, pk=request.POST.get("room"))
            from .workflows import allocate_residence

            try:
                allocate_residence(application, room, request.user, request=request)
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
            else:
                messages.success(request, "Room allocated and invoice raised where applicable.")
        elif action in ("approve", "reject"):
            application.status = (ResidenceApplication.Status.APPROVED if action == "approve"
                                  else ResidenceApplication.Status.REJECTED)
            application.processed_by = request.user
            application.save(update_fields=["status", "processed_by"])
            log_action(request.user, f"studentportal.residence.{action}", application,
                       request=request)
            messages.success(request, "Application updated.")
    return render(request, "studentportal/residence_manage.html", {
        "rows": ResidenceApplication.objects.select_related("student__user", "room"),
        "rooms": Room.objects.select_related("hostel"),
    })


@permission_required_code("boarding.manage")
@require_POST
def residence_request_decide(request, token):
    _feature(request, "student_residence")
    obj = get_object_or_404(ResidenceRequest, public_id=token)
    decision = request.POST.get("decision")
    if decision not in (ResidenceRequest.Status.APPROVED, ResidenceRequest.Status.REJECTED,
                        ResidenceRequest.Status.DONE):
        raise ValidationError("Unknown decision.")
    obj.status = decision
    obj.processed_by = request.user
    obj.save(update_fields=["status", "processed_by"])
    log_action(request.user, "studentportal.residence_request.decided", obj, request=request)
    messages.success(request, "Residence request updated.")
    return redirect("student_residence_manage")


# ---------- 8. learning and library ----------


@role_required("student")
def learning_hub(request):
    _feature(request, "student_learning")
    from library.models import Book, Loan
    from lms.models import ContentItem, LiveSession

    student = _student(request)
    if request.method == "POST" and request.POST.get("action") == "renew":
        loan = get_object_or_404(Loan, pk=request.POST.get("loan"), student=student)
        from library.services import renew_loan

        try:
            renew_loan(loan)
            log_action(request.user, "library.loan.renewed", loan, request=request)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        else:
            messages.success(request, f"Loan renewed until {loan.due_on}.")
        return redirect("student_learning_hub")
    from django.db.models import Q

    query = (request.GET.get("q") or "").strip()
    books = Book.objects.filter(is_active=True)
    if query:
        books = books.filter(Q(title__icontains=query) | Q(author__icontains=query)
                             | Q(isbn__icontains=query))
    course_ids = list(student.enrollments.values_list("course_id", flat=True).distinct())
    sessions = []
    materials = []
    if is_enabled("lms", getattr(request, "institution", None)):
        today = timezone.localdate()
        sessions = list(LiveSession.objects.filter(
            is_published=True, site__course_id__in=course_ids,
            site__is_published=True,
        ).select_related("site__course").order_by("starts_at")[:10])
        materials = list(ContentItem.objects.filter(
            section__site__course_id__in=course_ids,
            section__site__is_published=True,
            section__is_published=True,
            is_published=True,
        ).filter(
            Q(section__visible_from__isnull=True) | Q(section__visible_from__lte=today),
            Q(section__visible_until__isnull=True) | Q(section__visible_until__gte=today),
            Q(visible_from__isnull=True) | Q(visible_from__lte=today),
            Q(visible_until__isnull=True) | Q(visible_until__gte=today),
        ).select_related("section__site__course").order_by(
            "section__site__course__code", "section__order", "order")[:20])
    loans = []
    if is_enabled("library", getattr(request, "institution", None)):
        loans = list(Loan.objects.filter(student=student).select_related("book").order_by("-borrowed_on")[:20])
    resources = (getattr(request.institution, "settings", None) or {}).get("e_resources", [])
    log_sensitive_view(request, "Loan", student.pk, "student_learning_hub")
    return render(request, "studentportal/learning_hub.html", {
        "student": student, "sessions": sessions, "materials": materials,
        "loans": loans, "books": books.order_by("title")[:50], "query": query,
        "resources": resources if isinstance(resources, list) else [],
    })


# ---------- 9. wellbeing ----------


@role_required("student")
def wellbeing_support(request):
    _feature(request, "student_wellbeing")
    from counselling.models import CounsellingSession

    settings_obj = SchoolSettings.get(getattr(request, "institution", None))
    if not (settings_obj and settings_obj.wellbeing_enabled):
        raise Http404("Wellbeing support is not enabled for this institution.")
    student = _student(request)
    if request.method == "POST" and request.POST.get("action") == "book":
        slot = get_object_or_404(
            CounsellingSlot, public_id=request.POST.get("slot"), is_active=True)
        from .workflows import book_counselling

        try:
            book_counselling(slot, student, request=request)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        else:
            messages.success(request, "Your appointment is booked. It is not shared elsewhere.")
        return redirect("student_wellbeing_support")
    slots = CounsellingSlot.objects.filter(
        is_active=True, starts_at__gte=timezone.now()
    ).select_related("counsellor").order_by("starts_at")[:20]
    bookings = CounsellingBooking.objects.filter(student=student).select_related("slot")
    contacts = EmergencyContact.objects.filter(is_active=True)
    # Nothing about this page reaches the dashboard, menus or general logs.
    log_sensitive_view(request, "CounsellingBooking", student.pk, "wellbeing_support")
    return render(request, "studentportal/wellbeing.html", {
        "student": student, "slots": slots, "bookings": bookings, "contacts": contacts,
        "sessions": CounsellingSession.objects.filter(student=student)[:5],
    })


@permission_required_code("counselling.manage")
def counselling_slot_manage(request):
    _feature(request, "student_wellbeing")
    if request.method == "POST":
        starts = request.POST.get("starts_at", "").replace("T", " ")
        ends = request.POST.get("ends_at", "").replace("T", " ")
        try:
            starts_at = parse_datetime(starts)
            ends_at = parse_datetime(ends)
            if starts_at is None or ends_at is None:
                raise ValueError("Invalid date")
            if timezone.is_naive(starts_at):
                starts_at = timezone.make_aware(starts_at)
            if timezone.is_naive(ends_at):
                ends_at = timezone.make_aware(ends_at)
            slot = CounsellingSlot(
                counsellor=request.user,
                starts_at=starts_at,
                ends_at=ends_at,
                capacity=int(request.POST.get("capacity") or 1),
            )
            slot.full_clean()
            slot.save()
            messages.success(request, "Appointment slot opened.")
        except (ValueError, ValidationError):
            messages.error(request, "Enter a valid date, time and capacity.")
    return render(request, "studentportal/counselling_slots.html", {
        "rows": CounsellingSlot.objects.select_related("counsellor").order_by("starts_at"),
    })


@permission_required_code("counselling.manage")
def emergency_contact_manage(request):
    _feature(request, "student_wellbeing")
    if request.method == "POST":
        form = EmergencyContactForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Emergency contact saved.")
            return redirect("student_emergency_contacts")
    else:
        form = EmergencyContactForm()
    return render(request, "studentportal/emergency_contacts.html", {
        "form": form, "rows": EmergencyContact.objects.all(),
    })


# ---------- 10. personal details ----------


@role_required("student")
def detail_changes(request):
    _feature(request, "student_detail_changes")
    from .services import detail_rows

    student = _student(request)
    if request.method == "POST":
        form = DetailChangeRequestForm(request.POST, request.FILES)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.student = student
            obj.current_value = detail_rows(student).get(obj.field, "")
            obj.save()
            log_action(request.user, "studentportal.detail_change.submitted", obj, request=request)
            messages.success(request, "Correction request submitted to the registrar.")
            return redirect("student_detail_changes")
        messages.error(request, "Please correct the errors below.")
    else:
        form = DetailChangeRequestForm()
    rows = DetailChangeRequest.objects.filter(student=student)
    log_sensitive_view(request, "DetailChangeRequest", student.pk, "detail_changes")
    return render(request, "studentportal/detail_changes.html", {
        "student": student, "form": form, "rows": rows, "details": detail_rows(student),
    })


@permission_required_code("students.edit")
def detail_change_review(request):
    _feature(request, "student_detail_changes")
    from .workflows import decide_detail_change

    if request.method == "POST":
        obj = get_object_or_404(DetailChangeRequest, public_id=request.POST.get("request"))
        try:
            decide_detail_change(obj, request.POST.get("decision"), request.user, request=request,
                                 reason=request.POST.get("reason", ""))
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        else:
            messages.success(request, "Change request updated.")
    rows = DetailChangeRequest.objects.select_related("student__user")
    return render(request, "studentportal/detail_review.html", {"rows": rows[:200]})


# ---------- 11. consent ----------


@role_required("student")
def consent_centre(request):
    _feature(request, "student_consent_centre")
    from .consent import CATEGORIES, VERSION, current_choices, is_minor

    student = _student(request)
    if request.method == "POST":
        from .workflows import record_consent

        try:
            record_consent(student, request.POST, request, CATEGORIES, VERSION)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        else:
            messages.success(request, "Your consent choices have been saved.")
        return redirect("student_consent_centre")
    choices = current_choices(student)
    rows = []
    for category, text in CATEGORIES.items():
        row = choices.get(category)
        rows.append({
            "category": category, "text": text, "answer": row.answer if row else None,
            "decided_at": row.decided_at if row else None,
            "version": row.version if row else VERSION,
            "guardian": row.guardian_name if row else "",
        })
    log_sensitive_view(request, "ConsentChoice", student.pk, "consent_centre")
    return render(request, "studentportal/consent.html", {
        "student": student, "rows": rows, "version": VERSION,
        "minor": is_minor(student), "history": ConsentChoice.objects.filter(student=student)[:50],
    })


@role_required("student")
def consent_export(request):
    _feature(request, "student_consent_centre")
    import csv
    import io

    student = _student(request)
    rows = ConsentChoice.objects.filter(student=student).order_by("decided_at")
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["category", "version", "answer", "decided_at", "withdrawn_at", "guardian"])
    for row in rows:
        writer.writerow([
            row.category, row.version, row.answer, row.decided_at.isoformat(),
            row.withdrawn_at.isoformat() if row.withdrawn_at else "",
            row.guardian_name or (row.guardian.get_full_name() if row.guardian_id else ""),
        ])
    log_sensitive_view(request, "ConsentChoice", student.pk, "consent_export")
    response = HttpResponse(buffer.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="my-consent-history.csv"'
    return response


@role_required("student")
def who_can_see(request):
    _feature(request, "student_consent_centre")
    student = _student(request)
    log_sensitive_view(request, "Student", student.pk, "who_can_see")
    return render(request, "studentportal/who_can_see.html", {"student": student})


# ---------- 12. student services ----------


@role_required("student")
def student_services(request):
    _feature(request, "student_services")
    student = _student(request)
    form = EmploymentApplicationForm()
    bank_form = BankReferralForm()
    if request.method == "POST":
        kind = request.POST.get("kind")
        if kind == "employment":
            form = EmploymentApplicationForm(request.POST)
            if form.is_valid():
                obj = form.save(commit=False)
                obj.student = student
                obj.save()
                messages.success(request, "Employment application submitted.")
                form = EmploymentApplicationForm()
        elif kind == "bank":
            bank_form = BankReferralForm(request.POST)
            if bank_form.is_valid():
                obj = bank_form.save(commit=False)
                obj.student = student
                obj.save()
                messages.success(request, "Referral sent. The bank will contact you directly.")
                bank_form = BankReferralForm()
    eligibility = MealEligibility.objects.filter(student=student).order_by("-created_at").first()
    log_sensitive_view(request, "EmploymentApplication", student.pk, "student_services")
    return render(request, "studentportal/services.html", {
        "student": student, "form": form, "bank_form": bank_form,
        "applications": EmploymentApplication.objects.filter(student=student),
        "referrals": BankReferral.objects.filter(student=student),
        "eligibility": eligibility,
    })


@permission_required_code("careers.manage")
def service_review(request):
    _feature(request, "student_services")
    from .workflows import decide_service

    if request.method == "POST":
        obj = get_object_or_404(EmploymentApplication, public_id=request.POST.get("application"))
        try:
            decide_service(obj, request.POST.get("decision"), request.POST.get("decision_note", ""),
                           request=request)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        else:
            messages.success(request, "Application updated.")
    return render(request, "studentportal/service_review.html", {
        "rows": EmploymentApplication.objects.select_related("student__user"),
    })


@permission_required_code("catering.manage")
def meal_eligibility_manage(request):
    _feature(request, "student_services")
    if request.method == "POST":
        form = MealEligibilityForm(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.marked_by = request.user
            obj.save()
            messages.success(request, "Meal entitlement saved.")
            return redirect("student_meal_manage")
    else:
        form = MealEligibilityForm()
    return render(request, "studentportal/meal_manage.html", {
        "form": form, "rows": MealEligibility.objects.select_related("student__user")[:200],
    })


# ---------- 13. institutional email ----------


@role_required("student")
def institutional_email(request):
    _feature(request, "student_email")
    student = _student(request)
    institution = request.institution or student.institution
    domain = (getattr(institution, "settings", None) or {}).get("student_email_domain", "")
    address = f"{student.user.username}@{domain}" if domain else ""
    webmail = (getattr(institution, "settings", None) or {}).get("webmail_url", "")
    return render(request, "studentportal/institutional_email.html", {
        "student": student, "address": address, "webmail_url": webmail,
    })


# ---------- 14. security ----------


@role_required("student")
@require_POST
def sign_out_everywhere(request):
    _feature(request, "student_security")
    current_key = request.session.session_key
    removed = 0
    for session in Session.objects.all():
        if session.session_key == current_key:
            continue
        try:
            data = session.get_decoded()
        except Exception:
            continue
        if str(data.get("_auth_user_id")) == str(request.user.pk):
            session.delete()
            removed += 1
    request.session.cycle_key()
    log_action(request.user, "studentportal.security.sessions_cleared",
               after={"removed": removed}, request=request)
    messages.success(request, f"Signed out of {removed} other session(s).")
    return redirect("account_settings")
