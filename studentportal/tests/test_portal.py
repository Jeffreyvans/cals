from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from academics.models import (
    AcademicYear,
    Course,
    Enrollment,
    Programme,
    SchoolSettings,
    Student,
    Term,
)
from core.models import Institution
from core.modules import set_module
from core.roles import ensure_roles
from core.tenancy import use_institution
from finance.models import BankStatementLine, Invoice, JournalEntry, Payment
from finance.services import receive_payment
from studentportal.consent import CATEGORIES, VERSION
from studentportal.models import (
    ConsentChoice,
    CounsellingBooking,
    CounsellingSlot,
    DetailChangeRequest,
    DocumentRequest,
    EvaluationAnswer,
    EvaluationCompletion,
    EvaluationForm,
    EvaluationQuestion,
    MissingPaymentSearch,
    ProofOfPayment,
)
from studentportal.workflows import (
    book_counselling,
    create_document_request,
    decide_detail_change,
    decide_document_request,
    decide_proof,
    record_consent,
    submit_evaluation,
    trace_missing_payment,
)

User = get_user_model()

NEW_MODULES = (
    "student_tasks",
    "student_notices",
    "student_programmes",
    "student_fees_extra",
    "student_evaluations",
    "student_results_gate",
    "student_document_requests",
    "student_residence",
    "student_learning",
    "student_wellbeing",
    "student_detail_changes",
    "student_consent_centre",
    "student_services",
    "student_email",
    "student_security",
)


@override_settings(ROOT_URLCONF="config.urls")
class PortalTestCase(TestCase):
    """Two tenant fixtures with roles, so permission checks are realistic."""

    @classmethod
    def setUpTestData(cls):
        today = timezone.localdate()
        cls.inst = Institution.objects.create(
            name="Portal University", slug="portal-university", type="university")
        cls.other_inst = Institution.objects.create(
            name="Other University", slug="other-university", type="university")
        for institution in (cls.inst, cls.other_inst):
            with use_institution(institution):
                ensure_roles(institution)
                Programme.objects.create(
                    name="Diploma in IT", code=f"DIP-{institution.pk}", level="diploma")
                year = AcademicYear.objects.create(
                    name=str(today.year), start_date=today - timedelta(days=60),
                    end_date=today + timedelta(days=300), is_current=True)
                Term.objects.create(
                    academic_year=year, name="Semester 1",
                    start_date=today - timedelta(days=30), end_date=today + timedelta(days=120),
                    is_current=True)

        with use_institution(cls.inst):
            cls.programme = Programme.objects.get(code=f"DIP-{cls.inst.pk}")
            cls.term = Term.objects.get(academic_year__name=str(today.year))
            cls.student_user = User.objects.create_user(
                "portal_student", password="pw123456", role="student", institution=cls.inst)
            cls.student = Student.objects.create(
                user=cls.student_user, student_no="PU1001", status="enrolled",
                year_or_grade="1", programme=cls.programme)
            cls.other_student_user = User.objects.create_user(
                "portal_other_student", password="pw123456", role="student", institution=cls.inst)
            cls.other_student = Student.objects.create(
                user=cls.other_student_user, student_no="PU1002", status="enrolled",
                year_or_grade="1", programme=cls.programme)
            cls.bursar = User.objects.create_user(
                "portal_bursar", password="pw123456", role="bursar", institution=cls.inst)
            cls.admin = User.objects.create_user(
                "portal_admin", password="pw123456", role="admin", institution=cls.inst)

        with use_institution(cls.other_inst):
            cls.foreign_programme = Programme.objects.get(code=f"DIP-{cls.other_inst.pk}")
            cls.foreign_user = User.objects.create_user(
                "foreign_student", password="pw123456", role="student", institution=cls.other_inst)
            cls.foreign_student = Student.objects.create(
                user=cls.foreign_user, student_no="OTHER1001", status="enrolled",
                year_or_grade="1", programme=cls.foreign_programme)

    def enable(self, *codes):
        with use_institution(self.inst):
            for code in codes:
                set_module(self.inst, code, True)

    def enable_all(self):
        self.enable(*NEW_MODULES, "boarding", "lms", "library", "counselling",
                    "careers_attachment", "catering")

    def make_invoice(self, amount, student=None):
        with use_institution(self.inst):
            return Invoice.objects.create(
                student=student or self.student, description="Tuition",
                amount=amount, due_date=timezone.localdate())


class ModuleSwitchAndPermissionTests(PortalTestCase):
    STUDENT_URLS = (
        "studentportal:tasks", "studentportal:notices", "studentportal:programmes",
        "studentportal:proof_upload", "studentportal:proof_uploads",
        "studentportal:missing_payment", "studentportal:evaluations",
        "studentportal:document_requests", "studentportal:residence",
        "studentportal:learning_hub", "studentportal:wellbeing_support",
        "studentportal:detail_changes", "studentportal:consent",
        "studentportal:services", "studentportal:institutional_email",
    )

    def test_new_pages_are_404_until_the_institution_switches_them_on(self):
        self.client.force_login(self.student_user)
        for name in self.STUDENT_URLS:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 404)

    def test_student_pages_require_a_student_login(self):
        self.enable(*NEW_MODULES)
        self.client.force_login(self.bursar)
        for name in self.STUDENT_URLS:
            with self.subTest(name=name):
                self.assertIn(self.client.get(reverse(name)).status_code, (302, 403))

    def test_staff_pages_require_the_existing_permission_codes(self):
        self.enable_all()
        staff_pages = (
            "studentportal:task_manage", "studentportal:quick_links",
            "studentportal:gateways", "studentportal:proof_queue",
            "studentportal:missing_queue", "studentportal:evaluation_manage",
            "studentportal:document_review", "studentportal:residence_manage",
            "studentportal:counselling_slots", "studentportal:emergency_contacts",
            "studentportal:detail_review", "studentportal:service_review",
            "studentportal:meal_manage",
        )
        self.client.force_login(self.student_user)
        for name in staff_pages:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)
        self.client.force_login(self.admin)
        for name in staff_pages:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_student_owned_uuid_page_is_not_visible_to_another_tenant(self):
        self.enable("student_document_requests")
        with use_institution(self.inst):
            request = DocumentRequest.objects.create(
                student=self.student, kind=DocumentRequest.Kind.TRANSCRIPT)
        url = reverse("studentportal:document_request_detail", args=[request.public_id])
        self.assertNotIn(self.student.student_no, url)
        self.assertEqual(url.rstrip("/").rsplit("/", 1)[-1], str(request.public_id))
        self.assertNotRegex(url, r"/\d+(?:/|$)")

        self.client.force_login(self.foreign_user)
        self.assertEqual(self.client.get(url).status_code, 404)
        with use_institution(self.other_inst):
            self.assertFalse(DocumentRequest.objects.filter(pk=request.pk).exists())

        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(url).status_code, 200)


class PaymentWorkflowTests(PortalTestCase):
    def test_approved_proof_posts_exactly_one_balanced_ledger_payment(self):
        invoice = self.make_invoice(Decimal("100.00"))
        with use_institution(self.inst):
            proof = ProofOfPayment.objects.create(
                student=self.student, invoice=invoice, reference="ECO-12345",
                amount=Decimal("60.00"), paid_on=timezone.localdate(), bank="EcoCash")
            decided = decide_proof(proof, "approve", self.bursar)
            decided.refresh_from_db()
            payment = decided.linked_payment
            self.assertIsNotNone(payment)
            self.assertEqual(payment.amount, Decimal("60.00"))
            self.assertEqual(payment.method, Payment.Method.MOBILE)
            self.assertEqual(Payment.objects.filter(invoice=invoice).count(), 1)
            invoice.refresh_from_db()
            self.assertEqual(invoice.balance, Decimal("40.00"))
            entry = JournalEntry.objects.get(
                source_type="Payment", source_id=str(payment.pk))
            self.assertTrue(entry.is_balanced)
            self.assertEqual(entry.total_debit, Decimal("60.00"))
            self.assertEqual(entry.total_credit, Decimal("60.00"))
            with self.assertRaises(ValidationError):
                decide_proof(decided, "approve", self.bursar)
            self.assertEqual(Payment.objects.filter(invoice=invoice).count(), 1)

    def test_proof_cannot_credit_another_students_invoice(self):
        invoice = self.make_invoice(Decimal("100.00"), student=self.other_student)
        with use_institution(self.inst):
            proof = ProofOfPayment.objects.create(
                student=self.student, invoice=invoice, reference="ECO-BAD",
                amount=Decimal("20.00"), paid_on=timezone.localdate(), bank="EcoCash")
            with self.assertRaises(ValidationError):
                decide_proof(proof, "approve", self.bursar)
            self.assertEqual(Payment.objects.filter(invoice=invoice).count(), 0)

    def test_missing_payment_matches_one_bank_line_and_issues_a_receipt(self):
        invoice = self.make_invoice(Decimal("100.00"))
        with use_institution(self.inst):
            line = BankStatementLine.objects.create(
                date=timezone.localdate(), description="Bank transfer",
                amount=Decimal("75.00"), reference="NMB-998877")
            search = MissingPaymentSearch(
                reference="NMB-998877", paid_on=timezone.localdate(),
                amount=Decimal("75.00"), invoice=invoice)
            traced = trace_missing_payment(search, self.student)
            self.assertEqual(traced.status, MissingPaymentSearch.Status.LINKED)
            self.assertIsNotNone(traced.payment)
            line.refresh_from_db()
            self.assertEqual(line.matched_payment_id, traced.payment_id)
            invoice.refresh_from_db()
            self.assertEqual(invoice.balance, Decimal("25.00"))

    def test_missing_payment_without_a_certain_match_opens_a_ticket(self):
        with use_institution(self.inst):
            for _ in range(2):
                BankStatementLine.objects.create(
                    date=timezone.localdate(), description="Unclear transfer",
                    amount=Decimal("40.00"), reference="")
            search = MissingPaymentSearch(
                reference="UNKNOWN", paid_on=timezone.localdate(),
                amount=Decimal("40.00"))
            traced = trace_missing_payment(search, self.student)
            self.assertEqual(traced.status, MissingPaymentSearch.Status.TICKET)
            self.assertTrue(traced.ticket_no.startswith("MP-"))
            self.assertIsNone(traced.payment_id)


class EvaluationTests(PortalTestCase):
    def setUp(self):
        self.enable("student_evaluations", "student_results_gate")
        with use_institution(self.inst):
            self.course = Course.objects.create(
                code="CSC201", title="Database Systems", programme=self.programme)
            Enrollment.objects.create(
                student=self.student, course=self.course, term=self.term,
                mark=Decimal("93.00"))
            self.form = EvaluationForm.objects.create(
                title="Database Systems evaluation", course=self.course, term=self.term)
            self.rating_question = EvaluationQuestion.objects.create(
                form=self.form, text="Was the module well taught?", kind="rating",
                scale_max=5, required=True, sort_order=1)
            self.comment_question = EvaluationQuestion.objects.create(
                form=self.form, text="Anything else?", kind="comment",
                required=True, sort_order=2)
            settings_obj = SchoolSettings.get(self.inst)
            settings_obj.evaluation_results_gate = True
            settings_obj.evaluation_gate_explanation = "Complete your evaluation first."
            settings_obj.save()

    def test_gate_hides_marks_and_releases_them_after_completion(self):
        self.client.force_login(self.student_user)
        response = self.client.get(reverse("my_report"))
        html = response.content.decode("utf-8", errors="ignore")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Evaluation first", html)
        self.assertIn("Complete your evaluation first.", html)
        self.assertNotIn("93.00", html)

        with use_institution(self.inst):
            submit_evaluation(self.form, self.student, {
                f"rating_{self.rating_question.public_id}": "5",
                f"comment_{self.comment_question.public_id}": "Very useful, thank you.",
            })
        response = self.client.get(reverse("my_report"))
        html = response.content.decode("utf-8", errors="ignore")
        self.assertNotIn("Evaluation first", html)
        self.assertIn("93.00", html)

    def test_answers_are_anonymous_and_completion_is_tracked_separately(self):
        with use_institution(self.inst):
            submit_evaluation(self.form, self.student, {
                f"rating_{self.rating_question.public_id}": "4",
                f"comment_{self.comment_question.public_id}": "Good pace.",
            })
            answers = list(EvaluationAnswer.objects.filter(form=self.form))
            self.assertEqual(len(answers), 2)
            self.assertEqual(len({a.response_key for a in answers}), 1)
            self.assertFalse(
                any(field.name == "student" for field in EvaluationAnswer._meta.fields))
            self.assertTrue(
                EvaluationCompletion.objects.filter(form=self.form, student=self.student).exists())

        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("studentportal:evaluation_results", args=[self.form.public_id]))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8", errors="ignore")
        self.assertNotIn(self.student_user.username, html)
        self.assertIn("4", html)


class RequestWorkflowTests(PortalTestCase):
    def test_document_request_fee_gate_and_issue(self):
        self.enable("student_document_requests")
        with use_institution(self.inst):
            self.inst.settings = {"document_fees": {"transcript": "25.00"}}
            self.inst.save(update_fields=["settings"])
            self.student.institution.refresh_from_db()
            request_obj = DocumentRequest(kind=DocumentRequest.Kind.TRANSCRIPT)
            create_document_request(request_obj, self.student)
            self.assertEqual(request_obj.status, DocumentRequest.Status.PAYMENT_DUE)
            self.assertEqual(request_obj.fee_amount, Decimal("25.00"))
            with self.assertRaises(ValidationError):
                decide_document_request(request_obj, "approve", self.admin)
            payment, _credit = receive_payment(
                self.student, request_obj.invoice, Decimal("25.00"),
                method=Payment.Method.CASH, received_by=self.admin)
            self.assertIsNotNone(payment)
            request_obj.invoice.refresh_from_db()
            self.assertEqual(request_obj.invoice.balance, Decimal("0.00"))
            decide_document_request(request_obj, "approve", self.admin)
            decide_document_request(request_obj, "issue", self.admin)
            request_obj.refresh_from_db()
            self.assertEqual(request_obj.status, DocumentRequest.Status.ISSUED)
            self.assertIsNotNone(request_obj.issued_at)

    def test_detail_change_approval_updates_the_existing_record_once(self):
        self.enable("student_detail_changes")
        with use_institution(self.inst):
            request_obj = DetailChangeRequest.objects.create(
                student=self.student, field=DetailChangeRequest.Field.NAME,
                current_value=self.student.name, proposed_value="New Portal Student")
            decide_detail_change(request_obj, "approve", self.admin)
            self.student_user.refresh_from_db()
            self.assertEqual(self.student_user.first_name, "New")
            self.assertEqual(self.student_user.last_name, "Portal Student")
            with self.assertRaises(ValidationError):
                decide_detail_change(request_obj, "approve", self.admin)

    def test_counselling_slot_capacity_is_enforced(self):
        self.enable("student_wellbeing")
        with use_institution(self.inst):
            slot = CounsellingSlot.objects.create(
                counsellor=self.admin, starts_at=timezone.now() + timedelta(days=1),
                ends_at=timezone.now() + timedelta(days=1, hours=1), capacity=1)
            booking = book_counselling(slot, self.student)
            self.assertEqual(booking.status, CounsellingBooking.Status.BOOKED)
            with self.assertRaises(ValidationError):
                book_counselling(slot, self.other_student)

    def test_consent_is_versioned_and_withdrawal_keeps_the_history(self):
        self.enable("student_consent_centre")
        with use_institution(self.inst):
            record_consent(self.student, {"answer_publicity": "yes"}, None, CATEGORIES, VERSION)
            first = ConsentChoice.objects.get(
                student=self.student, category="publicity", withdrawn_at__isnull=True)
            self.assertEqual(first.version, VERSION)
            self.assertTrue(first.answer)
            record_consent(self.student, {"answer_publicity": "no"}, None, CATEGORIES, VERSION)
            first.refresh_from_db()
            self.assertIsNotNone(first.withdrawn_at)
            current = ConsentChoice.objects.get(
                student=self.student, category="publicity", withdrawn_at__isnull=True)
            self.assertFalse(current.answer)
            self.assertEqual(current.version, VERSION)
            self.assertEqual(current.text, first.text)
            self.assertEqual(
                ConsentChoice.objects.filter(student=self.student, category="publicity").count(), 2)

    def test_minor_consent_requires_a_guardian(self):
        with use_institution(self.inst):
            self.student.date_of_birth = timezone.localdate() - timedelta(days=17 * 365)
            self.student.save(update_fields=["date_of_birth"])
            payload = {"answer_publicity": "yes"}
            with self.assertRaises(ValidationError):
                record_consent(self.student, payload, None, CATEGORIES, VERSION)
            payload["guardian_name"] = "Parent Portal"
            payload["guardian_relationship"] = "Mother"
            record_consent(self.student, payload, None, CATEGORIES, VERSION)
            row = ConsentChoice.objects.get(student=self.student, category="publicity")
            self.assertEqual(row.guardian_name, "Parent Portal")


class LearningHubTests(PortalTestCase):
    def setUp(self):
        self.enable("student_learning", "lms")

    def test_only_visible_materials_for_enrolled_courses_are_shown(self):
        from lms.models import ContentItem, CourseSite, LiveSession, SiteSection

        with use_institution(self.inst):
            course = Course.objects.create(
                code="CSC301", title="Networks", programme=self.programme)
            Enrollment.objects.create(student=self.student, course=course, term=self.term)
            site = CourseSite.objects.create(course=course, created_by=self.admin)
            section = SiteSection.objects.create(site=site, title="Week 1")
            ContentItem.objects.create(section=section, title="Visible notes")
            ContentItem.objects.create(
                section=section, title="Hidden notes", is_published=False)
            LiveSession.objects.create(
                site=site, title="Live class", join_url="https://example.test/meet",
                starts_at=timezone.now() + timedelta(days=1),
                ends_at=timezone.now() + timedelta(days=1, hours=1), created_by=self.admin)
            other_course = Course.objects.create(
                code="CSC302", title="Not mine", programme=self.programme)
            other_site = CourseSite.objects.create(course=other_course, created_by=self.admin)
            other_section = SiteSection.objects.create(site=other_site, title="Week 1")
            ContentItem.objects.create(section=other_section, title="Other course notes")

        self.client.force_login(self.student_user)
        response = self.client.get(reverse("studentportal:learning_hub"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8", errors="ignore")
        self.assertIn("Visible notes", html)
        self.assertIn("Live class", html)
        self.assertNotIn("Hidden notes", html)
        self.assertNotIn("Other course notes", html)


class PhoneRenderingAndPerformanceTests(PortalTestCase):
    def setUp(self):
        self.enable_all()
        with use_institution(self.inst):
            settings_obj = SchoolSettings.get(self.inst)
            settings_obj.wellbeing_enabled = True
            settings_obj.save(update_fields=["wellbeing_enabled"])

    def test_new_student_pages_render_on_a_phone_viewport(self):
        self.client.force_login(self.student_user)
        headers = {"HTTP_USER_AGENT": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}
        pages = (
            "studentportal:tasks", "studentportal:notices", "studentportal:programmes",
            "studentportal:proof_uploads", "studentportal:missing_payment",
            "studentportal:evaluations", "studentportal:document_requests",
            "studentportal:residence", "studentportal:learning_hub",
            "studentportal:wellbeing_support", "studentportal:detail_changes",
            "studentportal:consent", "studentportal:services",
            "studentportal:institutional_email",
        )
        for name in pages:
            with self.subTest(name=name):
                response = self.client.get(reverse(name), **headers)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"<html", response.content.lower())
                self.assertIn(b"<main", response.content.lower())

    def test_dashboard_and_task_page_stay_within_query_and_size_budgets(self):
        self.client.force_login(self.student_user)
        for name in ("student_portal", "studentportal:tasks"):
            with self.subTest(name=name), CaptureQueriesContext(connection) as ctx:
                response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 200)
            self.assertLessEqual(len(ctx), 120)
            self.assertLess(len(response.content), 300 * 1024)
