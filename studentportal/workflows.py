"""State changes for student portal workflows.

These functions are the only place that post money to the existing ledger or
change a request's state. They lock rows and check state again so a retried
click can never create a second receipt.
"""

import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.audit import log_action
from core.email_types import GENERAL
from core.notifications import notify, send_email
from finance.models import BankStatementLine, Payment
from finance.services import receive_payment

from .models import (
    CounsellingBooking,
    CounsellingSlot,
    DetailChangeRequest,
    DocumentRequest,
    EmploymentApplication,
    MissingPaymentSearch,
    ProofOfPayment,
    ResidenceApplication,
)


def notify_user(user, subject, body, request=None, institution=None):
    """Send one in-app notification and, when possible, one central email."""
    if user is None or not getattr(user, "pk", None):
        return
    notify(user, subject, body, institution=institution)
    if getattr(user, "email", ""):
        send_email(
            GENERAL, user.email, subject, body, institution=institution or
            getattr(user, "institution", None))


@transaction.atomic
def submit_evaluation(form, student, post, request=None):
    """Store anonymous answers and remember completion in a separate row."""
    from .models import EvaluationAnswer, EvaluationCompletion
    from .services import outstanding_evaluations

    if EvaluationCompletion.objects.filter(form=form, student=student).exists():
        raise ValidationError("You have already completed this evaluation.")
    if form.pk not in {row.pk for row in outstanding_evaluations(student)}:
        raise ValidationError("This evaluation is not open to you.")
    if form.closes_at and form.closes_at <= timezone.now():
        raise ValidationError("This evaluation has closed.")
    answers = []
    response_key = uuid.uuid4()
    for question in form.questions.all():
        key = str(question.public_id)
        if question.kind == "rating":
            raw = post.get(f"rating_{key}", "").strip()
            if not raw and question.required:
                raise ValidationError(f"Please answer: {question.text}")
            rating = int(raw) if raw else None
            if rating is not None and not 1 <= rating <= question.scale_max:
                raise ValidationError(f"Rating for {question.text} is out of range.")
            answers.append(EvaluationAnswer(
                form=form, question=question, rating=rating, response_key=response_key))
        else:
            comment = post.get(f"comment_{key}", "").strip()
            if not comment and question.required:
                raise ValidationError(f"Please answer: {question.text}")
            answers.append(EvaluationAnswer(
                form=form, question=question, comment=comment[:2000],
                response_key=response_key))
    EvaluationAnswer.objects.bulk_create(answers)
    completion = EvaluationCompletion.objects.create(form=form, student=student)
    log_action(None, "studentportal.evaluation.submitted", completion, request=request,
               after={"form": form.pk})


@transaction.atomic
def create_document_request(obj, student, request=None):
    """Set the published fee and raise an invoice when a fee applies."""
    from finance.models import Invoice

    from .services import processing_fee

    obj.student = student
    obj.fee_amount = processing_fee(student, obj.kind)
    obj.save()
    if obj.fee_amount > 0:
        obj.invoice = Invoice.objects.create(
            student=student, description=f"{obj.get_kind_display()} fee",
            amount=obj.fee_amount, due_date=timezone.localdate() + timedelta(days=14))
        obj.status = DocumentRequest.Status.PAYMENT_DUE
        obj.save(update_fields=["invoice", "status"])
    log_action(None, "studentportal.document_request.submitted", obj, request=request,
               after={"kind": obj.kind, "fee": str(obj.fee_amount)})
    notify_staff(obj, "New document request", f"{student.name}: {obj.get_kind_display()}", request)
    return obj


def _document_fee_settled(obj):
    """Read the invoice balance, not a status that no payment flow updates."""
    if not obj.invoice_id:
        return True
    obj.invoice.refresh_from_db()
    return obj.invoice.balance <= 0


@transaction.atomic
def decide_document_request(obj, decision, actor, request=None, reason=""):
    """Approve, reject or issue a request after its fee is settled."""
    if decision == "approve":
        if not _document_fee_settled(obj):
            raise ValidationError("The document fee is still outstanding.")
        obj.status = DocumentRequest.Status.APPROVED
    elif decision == "issue":
        if not _document_fee_settled(obj):
            raise ValidationError("The document fee is still outstanding.")
        if obj.status not in (DocumentRequest.Status.APPROVED, DocumentRequest.Status.PAID):
            raise ValidationError("Approve the request before issuing the document.")
        obj.status = DocumentRequest.Status.ISSUED
        obj.issued_at = timezone.now()
    elif decision == "reject":
        if not reason:
            raise ValidationError("Give a reason for rejecting the request.")
        obj.status = DocumentRequest.Status.REJECTED
        obj.rejection_reason = reason[:1000]
    else:
        raise ValidationError("Unknown decision.")
    obj.approved_by = actor
    obj.save()
    log_action(actor, f"studentportal.document_request.{decision}", obj, request=request)
    if obj.student.user_id:
        notify_user(obj.student.user, "Document request update",
                    f"Your {obj.get_kind_display().lower()} request is "
                    f"{obj.get_status_display().lower()}.", request=request)
    return obj


@transaction.atomic
def allocate_residence(application, room, actor, request=None):
    """Allocate a room, create the boarding record and raise the term invoice."""
    from boarding.models import Boarder
    from finance.models import Invoice

    if application.status == ResidenceApplication.Status.ALLOCATED:
        raise ValidationError("This application already has a room.")
    boarder, _created = Boarder.objects.get_or_create(
        student=application.student, defaults={"status": Boarder.Status.ACTIVE})
    boarder.room = room
    boarder.status = Boarder.Status.ACTIVE
    boarder.save()
    fee = Decimal(str((getattr(application.student.institution, "settings", None) or {})
                      .get("boarding_fee", 0) or 0))
    if fee > 0:
        application.invoice = Invoice.objects.create(
            student=application.student, description=f"Residence fee - {room}",
            amount=fee, due_date=timezone.localdate() + timedelta(days=14))
    application.room = room
    application.status = ResidenceApplication.Status.ALLOCATED
    application.processed_by = actor
    application.save()
    log_action(actor, "studentportal.residence.allocated", application, request=request)
    if application.student.user_id:
        notify_user(application.student.user, "Residence allocation",
                    f"You have been allocated {room}.", request=request)
    return application


@transaction.atomic
def book_counselling(slot, student, request=None):
    CounsellingSlot.objects.select_for_update().get(pk=slot.pk)
    if slot.capacity <= CounsellingBooking.objects.filter(
            slot=slot, status=CounsellingBooking.Status.BOOKED).count():
        raise ValidationError("This appointment slot is full.")
    booking, created = CounsellingBooking.objects.get_or_create(slot=slot, student=student)
    if not created and booking.status != CounsellingBooking.Status.CANCELLED:
        raise ValidationError("You already have this appointment.")
    booking.status = CounsellingBooking.Status.BOOKED
    booking.save()
    log_action(None, "studentportal.counselling.booked", booking, request=request)
    return booking


@transaction.atomic
def decide_detail_change(obj, decision, actor, request=None, reason=""):
    """Apply an approved correction to the existing user/student fields."""
    if obj.status != DetailChangeRequest.Status.PENDING:
        raise ValidationError("This correction has already been decided.")
    if decision == "approve":
        user = obj.student.user
        if obj.field == DetailChangeRequest.Field.NAME:
            parts = obj.proposed_value.strip().split(" ", 1)
            user.first_name = parts[0]
            user.last_name = parts[1] if len(parts) > 1 else ""
            user.save(update_fields=["first_name", "last_name"])
        elif obj.field == DetailChangeRequest.Field.CONTACT:
            for part in obj.proposed_value.split(";"):
                value = part.strip()
                if "@" in value:
                    user.email = value
                elif value:
                    user.phone = value
            user.save(update_fields=["email", "phone"])
        elif obj.field == DetailChangeRequest.Field.ID_NUMBER:
            obj.student.id_number = obj.proposed_value.strip()
            obj.student.save(update_fields=["id_number"])
        elif obj.field == DetailChangeRequest.Field.NEXT_OF_KIN:
            parts = [part.strip() for part in obj.proposed_value.split(";", 1)]
            obj.student.guardian_name = parts[0]
            obj.student.guardian_phone = parts[1] if len(parts) > 1 else ""
            obj.student.save(update_fields=["guardian_name", "guardian_phone"])
        obj.status = DetailChangeRequest.Status.APPROVED
    elif decision == "reject":
        if not reason:
            raise ValidationError("Give a reason for rejecting the correction.")
        obj.note = reason[:1000]
        obj.status = DetailChangeRequest.Status.REJECTED
    else:
        raise ValidationError("Unknown decision.")
    obj.reviewed_by = actor
    obj.reviewed_at = timezone.now()
    obj.save()
    log_action(actor, f"studentportal.detail_change.{decision}", obj, request=request)
    if obj.student.user_id:
        notify_user(obj.student.user, "Details correction update",
                    f"Your {obj.get_field_display().lower()} correction is "
                    f"{obj.get_status_display().lower()}.", request=request)
    return obj


@transaction.atomic
def record_consent(student, post, request, categories, version):
    """Record answers with their wording version; withdrawal is immediate."""
    from .consent import is_minor
    from .models import ConsentChoice

    minor = is_minor(student)
    guardian_name = (post.get("guardian_name") or "").strip()
    guardian_relation = (post.get("guardian_relationship") or "").strip()
    if minor and not guardian_name:
        raise ValidationError("A parent or guardian must answer for this student.")
    changed = False
    for category, text in categories.items():
        answer_key = f"answer_{category}"
        if answer_key not in post:
            continue
        value = post.get(answer_key)
        if value not in ("yes", "no", "skip"):
            raise ValidationError("Choose yes, no or no answer for each item.")
        answer = None if value == "skip" else value == "yes"
        ConsentChoice.objects.filter(
            student=student, category=category, withdrawn_at__isnull=True).update(
                withdrawn_at=timezone.now())
        ConsentChoice.objects.create(
            student=student, category=category, version=version, text=text,
            answer=answer, guardian_name=guardian_name if minor else "",
            guardian_relationship=guardian_relation if minor else "")
        changed = True
    if not changed:
        raise ValidationError("No consent choices were submitted.")
    log_action(None, "studentportal.consent.recorded", None, request=request,
               model_name="ConsentChoice", object_id=str(student.pk))


def notify_staff(obj, subject, body, request=None):
    users = get_user_model().objects.filter(role__in=["admin", "registrar"], is_active=True)[:20]
    for user in users:
        notify(user, subject, body)


@transaction.atomic
def decide_service(application, status, decision_note="", request=None):
    if status not in (EmploymentApplication.Status.OPEN, EmploymentApplication.Status.CLOSED):
        raise ValidationError("Unknown decision.")
    application.status = status
    application.decision = decision_note[:500]
    application.save()
    log_action(None, "studentportal.employment.decided", application, request=request)
    if application.student.user_id:
        notify_user(application.student.user, "Employment application update",
                    f"Your application is now {application.get_status_display().lower()}.",
                    request=request)
    return application


@transaction.atomic
def decide_proof(proof, decision, actor, request=None, reason="", invoice_id=None):
    """Approve or reject one proof; approval posts one payment to the ledger."""
    locked = ProofOfPayment.objects.select_for_update().get(pk=proof.pk)
    if locked.status != ProofOfPayment.Status.PENDING:
        raise ValidationError("This upload has already been decided.")
    if decision == "approve":
        from finance.models import Invoice

        invoice = Invoice.objects.select_for_update().get(pk=invoice_id) if invoice_id else locked.invoice
        if invoice is None:
            raise ValidationError("Choose an invoice before approving this payment.")
        if invoice.student_id != locked.student_id:
            raise ValidationError("That invoice belongs to another student.")
        if Payment.objects.filter(
                invoice__student=locked.student, reference=locked.reference,
                amount=locked.amount).exists():
            raise ValidationError("This reference has already been credited to the ledger.")
        method = (Payment.Method.MOBILE if "ecocash" in (locked.bank or "").lower()
                  else Payment.Method.BANK)
        payment, _credit = receive_payment(
            locked.student, invoice, Decimal(locked.amount), method=method,
            reference=locked.reference, payer_name=locked.student.name,
            received_by=actor, currency=invoice.currency or "")
        locked.invoice = invoice
        locked.linked_payment = payment
        locked.status = ProofOfPayment.Status.APPROVED
        locked.rejection_reason = ""
    elif decision == "reject":
        if not reason:
            raise ValidationError("Give a reason when rejecting an upload.")
        locked.status = ProofOfPayment.Status.REJECTED
        locked.rejection_reason = reason[:1000]
    else:
        raise ValidationError("Unknown decision.")
    locked.reviewed_by = actor
    locked.reviewed_at = timezone.now()
    locked.save()
    log_action(actor, f"studentportal.proof.{decision}", locked, request=request,
               after={"status": locked.status, "payment": str(locked.linked_payment_id or "")})
    if locked.student.user_id:
        notify_user(locked.student.user, "Proof of payment update",
                    f"Your proof for {locked.reference} is now "
                    f"{locked.get_status_display().lower()}.", request=request)
    return locked


@transaction.atomic
def trace_missing_payment(search, student, request=None):
    """Look for a bank line by reference, then by exact amount and date."""
    lines = BankStatementLine.objects.filter(matched_payment__isnull=True)
    exact = list(lines.filter(reference__iexact=search.reference)[:5])
    if not exact:
        exact = list(lines.filter(amount=search.amount, date=search.paid_on)[:5])
    search.student = student
    search.save()
    if len(exact) == 1:
        line = exact[0]
        search.bank_line = line
        duplicate = Payment.objects.filter(
            invoice__student=student, reference=search.reference,
            amount=search.amount).exists()
        if search.invoice_id and not duplicate:
            payment, _credit = receive_payment(
                student, search.invoice, Decimal(search.amount), method=Payment.Method.BANK,
                reference=search.reference, payer_name=student.name,
                received_by=None, currency=search.invoice.currency or "")
            line.matched_payment = payment
            line.save(update_fields=["matched_payment"])
            search.payment = payment
            search.status = MissingPaymentSearch.Status.LINKED
            search.note = "Payment linked to your account. A receipt has been issued."
        else:
            search.status = MissingPaymentSearch.Status.TICKET
            search.ticket_no = f"MP-{search.pk:06d}"
            search.note = (
                "This reference is already on your account. The bursar will check it."
                if duplicate else
                "A matching bank line was found. The bursar will attach it to an invoice.")
    else:
        search.status = MissingPaymentSearch.Status.TICKET
        search.ticket_no = f"MP-{search.pk:06d}"
        search.note = "No certain match was found. A bursar ticket has been opened."
    search.save()
    log_action(None, "studentportal.missing_payment.traced", search, request=request,
               after={"status": search.status, "ticket": search.ticket_no})
    notify_staff_of_ticket(search, request)
    return search


def notify_staff_of_ticket(search, request=None):
    if search.status != MissingPaymentSearch.Status.TICKET:
        return
    from django.db.models import Q

    users = get_user_model().objects.filter(
        Q(role="bursar") | Q(is_superuser=True), is_active=True)[:20]
    for user in users:
        notify(user, "Missing payment ticket", f"Ticket {search.ticket_no} needs review.")


@transaction.atomic
def resolve_missing_payment(search, actor, request=None):
    """Bursar closes a ticket after allocating the bank line."""
    locked = MissingPaymentSearch.objects.select_for_update().get(pk=search.pk)
    if locked.status == MissingPaymentSearch.Status.RESOLVED:
        raise ValidationError("This ticket is already resolved.")
    if locked.status not in (MissingPaymentSearch.Status.TICKET,
                             MissingPaymentSearch.Status.LINKED):
        raise ValidationError("This search has no open ticket to resolve.")
    if locked.status == MissingPaymentSearch.Status.LINKED and not locked.payment_id:
        raise ValidationError("Attach a payment before resolving this search.")
    locked.status = MissingPaymentSearch.Status.RESOLVED
    locked.resolved_by = actor
    locked.save(update_fields=["status", "resolved_by"])
    log_action(actor, "studentportal.missing_payment.resolved", locked, request=request)
    if locked.student.user_id:
        notify_user(locked.student.user, "Payment search update",
                    "Your missing payment search has been resolved.", request=request)
    return locked
