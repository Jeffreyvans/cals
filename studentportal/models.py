"""Student-facing portal extensions.

Every row is tenant-scoped. Student-owned rows use UUID public identifiers so
no page needs a student number or database key in its address.
"""

import uuid
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from core.models import TenantModel
from core.uploads import document_upload_to, document_upload_validator


class PublicIdModel(TenantModel):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True


class StudentTask(PublicIdModel):
    """An action the institution asks one or more students to complete."""

    class Kind(models.TextChoices):
        SURVEY = "survey", "Complete a survey"
        DOCUMENT = "document", "Upload a document"
        CONSENT = "consent", "Respond to a consent request"
        EVALUATION = "evaluation", "Finish an evaluation"
        CONFIRM = "confirm", "Confirm your details"

    class Audience(models.TextChoices):
        EVERYONE = "everyone", "Everyone"
        PROGRAMME = "programme", "A programme"
        CLASS = "class", "A class"
        STUDENT = "student", "One student"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.CONFIRM)
    audience = models.CharField(max_length=20, choices=Audience.choices, default=Audience.EVERYONE)
    programme = models.ForeignKey(
        "academics.Programme", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="student_tasks")
    school_class = models.ForeignKey(
        "academics.SchoolClass", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="student_tasks")
    student = models.ForeignKey(
        "academics.Student", null=True, blank=True, on_delete=models.CASCADE,
        related_name="assigned_tasks")
    due_date = models.DateField(null=True, blank=True)
    link = models.CharField(max_length=300, blank=True)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="student_tasks_created")

    class Meta:
        ordering = ["due_date", "-priority", "-created_at"]

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.link and not (self.link.startswith("/") or self.link.lower().startswith(
                ("http://", "https://"))):
            raise ValidationError({"link": "Use a safe http(s) address or an internal path."})
        target = {
            self.Audience.PROGRAMME: self.programme_id,
            self.Audience.CLASS: self.school_class_id,
            self.Audience.STUDENT: self.student_id,
        }.get(self.audience)
        if self.audience != self.Audience.EVERYONE and target is None:
            raise ValidationError("Choose the programme, class or student for this task.")

    def is_overdue(self):
        return bool(self.due_date and self.due_date < timezone.localdate())


class TaskCompletion(PublicIdModel):
    task = models.ForeignKey(StudentTask, on_delete=models.CASCADE, related_name="completions")
    student = models.ForeignKey(
        "academics.Student", on_delete=models.CASCADE, related_name="task_completions")
    completed_at = models.DateTimeField(default=timezone.now)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["task", "student"], name="uniq_task_completion")
        ]

    def __str__(self):
        return f"{self.student} completed {self.task}"


class QuickLink(PublicIdModel):
    """A handbook, form, calendar or external link chosen by the institution."""

    class Category(models.TextChoices):
        HANDBOOK = "handbook", "Handbook"
        FORM = "form", "Form"
        CALENDAR = "calendar", "Calendar"
        EXTERNAL = "external", "External link"
        OTHER = "other", "Other download"

    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER)
    url = models.CharField(max_length=300, blank=True)
    file = models.FileField(
        upload_to=document_upload_to("student_portal/quick_links"), blank=True,
        validators=[document_upload_validator])
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "title"]

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.url and not (self.url.startswith("/") or self.url.lower().startswith(
                ("http://", "https://"))):
            raise ValidationError({"url": "Use a safe http(s) address or an internal path."})
        if not self.url and not self.file:
            raise ValidationError("Add a link or a file for this quick link.")

    @property
    def target(self):
        return self.file.url if self.file else self.url


class ProgrammeHistory(PublicIdModel):
    """One programme in a student's record, across repeat or transfer study."""

    class State(models.TextChoices):
        CURRENT = "current", "Current"
        COMPLETED = "completed", "Completed"
        PREVIOUS = "previous", "Previous"
        LAPSED = "lapsed", "Lapsed"
        DISCONTINUED = "discontinued", "Discontinued"

    student = models.ForeignKey(
        "academics.Student", on_delete=models.CASCADE, related_name="programme_history")
    programme = models.ForeignKey(
        "academics.Programme", on_delete=models.PROTECT, related_name="student_history")
    state = models.CharField(max_length=20, choices=State.choices, default=State.CURRENT)
    start_date = models.DateField(default=date.today)  # noqa: DJ011 - deliberate enrolment date
    end_date = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-start_date", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["institution", "student", "programme", "start_date"],
                name="uniq_student_programme_start")
        ]

    def __str__(self):
        return f"{self.student}: {self.programme} ({self.get_state_display()})"


class GatewayOption(PublicIdModel):
    """Which online payment options this institution offers students."""

    class Code(models.TextChoices):
        PAYNOW = "paynow", "Paynow"
        ECOCASH = "ecocash", "EcoCash"
        BANK = "bank", "Bank transfer"

    code = models.CharField(max_length=20, choices=Code.choices)
    label = models.CharField(max_length=120, blank=True)
    enabled = models.BooleanField(default=False)
    instructions = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["institution", "code"], name="uniq_gateway_option")
        ]

    def __str__(self):
        return self.label or self.get_code_display()


class ProofOfPayment(PublicIdModel):
    """A student upload for money paid by bank or transfer."""

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for bursar"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    student = models.ForeignKey(
        "academics.Student", on_delete=models.CASCADE, related_name="proof_uploads")
    invoice = models.ForeignKey(
        "finance.Invoice", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="proof_uploads")
    reference = models.CharField(max_length=80)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    paid_on = models.DateField()
    bank = models.CharField(max_length=120, blank=True)
    file = models.FileField(
        upload_to=document_upload_to("student_portal/proofs"),
        validators=[document_upload_validator])
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    rejection_reason = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="proofs_reviewed")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    linked_payment = models.ForeignKey(
        "finance.Payment", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="proof_uploads")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.student}: {self.reference} {self.amount}"


class MissingPaymentSearch(PublicIdModel):
    """A student's request to trace money that has not reached their account."""

    class Status(models.TextChoices):
        SEARCHED = "searched", "Searched"
        LINKED = "linked", "Payment linked"
        TICKET = "ticket", "Ticket opened"
        RESOLVED = "resolved", "Resolved"

    student = models.ForeignKey(
        "academics.Student", on_delete=models.CASCADE, related_name="missing_payment_searches")
    reference = models.CharField(max_length=80)
    paid_on = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    invoice = models.ForeignKey(
        "finance.Invoice", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="missing_payment_searches")
    bank_line = models.ForeignKey(
        "finance.BankStatementLine", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="missing_payment_searches")
    payment = models.ForeignKey(
        "finance.Payment", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="missing_payment_searches")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SEARCHED)
    ticket_no = models.CharField(max_length=40, blank=True)
    note = models.TextField(blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="missing_payments_resolved")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reference} {self.amount} ({self.get_status_display()})"


class EvaluationForm(PublicIdModel):
    """A course or lecturer evaluation created by an administrator."""

    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    course = models.ForeignKey(
        "academics.Course", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="evaluation_forms")
    lecturer = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="evaluation_forms")
    term = models.ForeignKey(
        "academics.Term", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="evaluation_forms")
    is_active = models.BooleanField(default=True)
    closes_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if not self.course_id and not self.lecturer_id:
            raise ValidationError("Choose a course or a lecturer for this evaluation.")


class EvaluationQuestion(PublicIdModel):
    form = models.ForeignKey(EvaluationForm, on_delete=models.CASCADE, related_name="questions")
    text = models.CharField(max_length=300)
    kind = models.CharField(
        max_length=10, choices=[("rating", "Rating"), ("comment", "Comment")],
        default="rating")
    scale_max = models.PositiveSmallIntegerField(default=5)
    required = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "pk"]

    def __str__(self):
        return self.text


class EvaluationAnswer(PublicIdModel):
    """An anonymous answer. There is deliberately no student foreign key."""

    form = models.ForeignKey(EvaluationForm, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(EvaluationQuestion, on_delete=models.CASCADE,
                                 related_name="answers")
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    comment = models.TextField(blank=True)
    response_key = models.UUIDField(default=uuid.uuid4, editable=False)

    class Meta:
        ordering = ["question__sort_order", "pk"]


class EvaluationCompletion(PublicIdModel):
    """Completion is tracked separately so answers can stay anonymous."""

    form = models.ForeignKey(EvaluationForm, on_delete=models.CASCADE,
                             related_name="completions")
    student = models.ForeignKey(
        "academics.Student", on_delete=models.CASCADE, related_name="evaluation_completions")
    completed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["form", "student"], name="uniq_evaluation_completion")
        ]


class DocumentRequest(PublicIdModel):
    """A request for an official document with its fee and delivery choice."""

    class Kind(models.TextChoices):
        TRANSCRIPT = "transcript", "Official transcript"
        CERTIFICATE = "certificate", "Certificate"
        PROOF = "proof", "Proof of enrolment"
        CLEARANCE = "clearance", "Clearance letter"

    class Delivery(models.TextChoices):
        DOWNLOAD = "download", "Download"
        COLLECTION = "collection", "Collect from the office"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        PAYMENT_DUE = "payment_due", "Awaiting payment"
        PAID = "paid", "Paid"
        IN_REVIEW = "in_review", "In review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        ISSUED = "issued", "Ready"

    student = models.ForeignKey(
        "academics.Student", on_delete=models.CASCADE, related_name="document_requests")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    delivery = models.CharField(max_length=20, choices=Delivery.choices, default=Delivery.DOWNLOAD)
    note = models.TextField(blank=True)
    fee_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    invoice = models.ForeignKey(
        "finance.Invoice", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="document_requests")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    rejection_reason = models.TextField(blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="document_requests_approved")
    issued_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class ResidenceApplication(PublicIdModel):
    """A student's application for a place in residence."""

    class Status(models.TextChoices):
        APPLIED = "applied", "Applied"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        ALLOCATED = "allocated", "Room allocated"
        CANCELLED = "cancelled", "Cancelled"

    student = models.ForeignKey(
        "academics.Student", on_delete=models.CASCADE, related_name="residence_applications")
    hostel_preference = models.ForeignKey(
        "boarding.Hostel", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="applications")
    room_type = models.CharField(max_length=40, blank=True)
    preferred_from = models.DateField(default=date.today)  # noqa: DJ011
    preferences = models.JSONField(default=dict, blank=True)
    note = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.APPLIED)
    room = models.ForeignKey(
        "boarding.Room", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="residence_applications")
    invoice = models.ForeignKey(
        "finance.Invoice", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="residence_applications")
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="residence_applications_processed")

    class Meta:
        ordering = ["-created_at"]


class ResidenceRequest(PublicIdModel):
    """A room change or check-out request."""

    class Kind(models.TextChoices):
        CHANGE = "change", "Room change"
        CHECKOUT = "checkout", "Check out"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        DONE = "done", "Done"

    student = models.ForeignKey(
        "academics.Student", on_delete=models.CASCADE, related_name="residence_requests")
    application = models.ForeignKey(
        ResidenceApplication, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="requests")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="residence_requests_processed")

    class Meta:
        ordering = ["-created_at"]


class CounsellingSlot(PublicIdModel):
    counsellor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="counselling_slots")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    capacity = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["starts_at"]

    def __str__(self):
        return f"{timezone.localtime(self.starts_at):%d %b %H:%M}"


class CounsellingBooking(PublicIdModel):
    class Status(models.TextChoices):
        BOOKED = "booked", "Booked"
        CANCELLED = "cancelled", "Cancelled"
        COMPLETED = "completed", "Completed"

    student = models.ForeignKey(
        "academics.Student", on_delete=models.CASCADE, related_name="counselling_bookings")
    slot = models.ForeignKey(CounsellingSlot, on_delete=models.CASCADE, related_name="bookings")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.BOOKED)

    class Meta:
        ordering = ["slot__starts_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "slot"], name="uniq_student_counselling_slot")
        ]


class EmergencyContact(PublicIdModel):
    label = models.CharField(max_length=120)
    phone = models.CharField(max_length=60)
    detail = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "label"]

    def __str__(self):
        return f"{self.label}: {self.phone}"


class DetailChangeRequest(PublicIdModel):
    """A proposed correction to personal details, approved by the registrar."""

    class Field(models.TextChoices):
        NAME = "name", "Full name"
        ID_NUMBER = "id_number", "ID number"
        CONTACT = "contact", "Contact details"
        NEXT_OF_KIN = "next_of_kin", "Next of kin"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    student = models.ForeignKey(
        "academics.Student", on_delete=models.CASCADE, related_name="detail_change_requests")
    field = models.CharField(max_length=20, choices=Field.choices)
    current_value = models.CharField(max_length=200, blank=True)
    proposed_value = models.CharField(max_length=200)
    document = models.FileField(
        upload_to=document_upload_to("student_portal/detail_changes"), blank=True,
        validators=[document_upload_validator])
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    note = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="detail_change_requests_reviewed")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class ConsentChoice(PublicIdModel):
    """One consent decision. A new row records every change and withdrawal."""

    class Category(models.TextChoices):
        PUBLICITY = "publicity", "Use of photos or videos for publicity"
        SPONSOR = "sponsor", "Sharing results with a sponsor"
        MARKETING = "marketing", "Receiving marketing"
        PARTNERS = "partners", "Sharing with partner organisations"

    student = models.ForeignKey(
        "academics.Student", on_delete=models.CASCADE, related_name="consent_choices")
    category = models.CharField(max_length=20, choices=Category.choices)
    version = models.CharField(max_length=20)
    text = models.TextField()
    answer = models.BooleanField(null=True, blank=True)
    decided_at = models.DateTimeField(default=timezone.now)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    guardian = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="guardian_consents")
    guardian_name = models.CharField(max_length=150, blank=True)
    guardian_relationship = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ["-decided_at", "-pk"]


class EmploymentApplication(PublicIdModel):
    """A student employment submission managed by the careers office."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    student = models.ForeignKey(
        "academics.Student", on_delete=models.CASCADE, related_name="employment_applications")
    title = models.CharField(max_length=180)
    employer = models.CharField(max_length=180, blank=True)
    detail = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    decision = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-created_at"]


class MealEligibility(PublicIdModel):
    student = models.ForeignKey(
        "academics.Student", on_delete=models.CASCADE, related_name="meal_eligibilities")
    eligible = models.BooleanField(default=False)
    valid_until = models.DateField(null=True, blank=True)
    marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="meal_eligibilities_marked")

    class Meta:
        ordering = ["-created_at"]


class BankReferral(PublicIdModel):
    """A referral to a partner bank. No account or card details are stored."""

    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        REFERRED = "referred", "Sent to partner"
        COMPLETED = "completed", "Completed"

    student = models.ForeignKey(
        "academics.Student", on_delete=models.CASCADE, related_name="bank_referrals")
    partner = models.CharField(max_length=120)
    note = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SUBMITTED)

    class Meta:
        ordering = ["-created_at"]

    def clean(self):
        super().clean()
        forbidden = ("password", "pin", "card number", "account number")
        lowered = f"{self.partner} {self.note}".lower()
        if any(word in lowered for word in forbidden):
            raise ValidationError("Do not enter banking credentials or account numbers.")
