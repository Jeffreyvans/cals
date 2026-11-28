
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from academics.models import (
    Programme,
    SchoolSettings,
    Student,
    StudentAchievement,
    StudentGoal,
    StudentRequest,
    StudyPlanItem,
    WellbeingRequest,
)

User = get_user_model()


class StudentRequestCentreTests(TestCase):
    def setUp(self):
        self.student_user = User.objects.create_user(
            username="stu_req", password="pw123456", role="student",
            first_name="Sam", last_name="Student")
        self.registrar = User.objects.create_user(
            username="reg_req", password="pw123456", role="registrar")
        self.programme = Programme.objects.create(
            name="Diploma", code="DIPR", level="diploma")
        self.student = Student.objects.create(
            user=self.student_user, student_no="SR1", status="enrolled",
            year_or_grade="1", programme=self.programme)

    def test_student_can_submit_and_view_request(self):
        self.client.force_login(self.student_user)
        resp = self.client.post(reverse("student_requests"), {
            "category": "transcript", "subject": "Need transcript",
            "detail": "For internship application."})
        self.assertEqual(resp.status_code, 302)
        req = StudentRequest.objects.get(student=self.student)
        self.assertEqual(req.status, StudentRequest.Status.SUBMITTED)
        page = self.client.get(reverse("student_requests"))
        self.assertContains(page, "Need transcript")
        self.assertContains(page, "Submitted")

    def test_registrar_can_review_request(self):
        req = StudentRequest.objects.create(
            student=self.student, category="transcript", subject="Need transcript")
        self.client.force_login(self.registrar)
        resp = self.client.post(reverse("student_request_review_detail", args=[req.pk]), {
            "status": "in_review", "staff_note": "Processing"})
        self.assertEqual(resp.status_code, 302)
        req.refresh_from_db()
        self.assertEqual(req.status, StudentRequest.Status.IN_REVIEW)
        self.assertEqual(req.staff_note, "Processing")


class StudentGoalsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="stu_goal", password="pw123456", role="student")
        self.programme = Programme.objects.create(name="Dip", code="DIPG", level="diploma")
        self.student = Student.objects.create(
            user=self.user, student_no="SG1", status="enrolled",
            year_or_grade="1", programme=self.programme)
        self.client.force_login(self.user)

    def test_student_can_create_goal_and_plan_item(self):
        self.client.post(reverse("student_goals"), {
            "action": "add_goal", "title": "Get A in Maths",
            "target_grade": "A", "status": "active", "notes": ""})
        self.assertTrue(StudentGoal.objects.filter(student=self.student, title="Get A in Maths").exists())
        self.client.post(reverse("student_goals"), {
            "action": "add_plan", "title": "Revise algebra",
            "duration_minutes": 45, "completed": False, "notes": ""})
        self.assertTrue(StudyPlanItem.objects.filter(student=self.student, title="Revise algebra").exists())


class StudentAchievementsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="stu_ach", password="pw123456", role="student", first_name="A", last_name="Student")
        self.programme = Programme.objects.create(name="Dip", code="DIPA", level="diploma")
        self.student = Student.objects.create(
            user=self.user, student_no="SA1", status="enrolled",
            year_or_grade="1", programme=self.programme)
        self.client.force_login(self.user)

    def test_student_can_add_achievement_and_export_cv(self):
        resp = self.client.post(reverse("student_achievements"), {
            "kind": "award", "title": "Best project", "description": "Science fair",
            "date_awarded": "2026-10-01"})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(StudentAchievement.objects.filter(student=self.student, title="Best project").exists())
        export = self.client.get(reverse("student_achievements_export"))
        self.assertEqual(export.status_code, 200)
        self.assertContains(export, "Best project")


class WellbeingRequestTests(TestCase):
    def setUp(self):
        self.student_user = User.objects.create_user(
            username="stu_wb", password="pw123456", role="student")
        self.admin = User.objects.create_user(
            username="admin_wb", password="pw123456", role="admin")
        self.programme = Programme.objects.create(name="Dip", code="DIPW", level="diploma")
        self.student = Student.objects.create(
            user=self.student_user, student_no="SW1", status="enrolled",
            year_or_grade="1", programme=self.programme)
        settings_obj = SchoolSettings.get()
        if settings_obj:
            settings_obj.wellbeing_enabled = True
            settings_obj.save(update_fields=["wellbeing_enabled"])

    def test_student_can_submit_private_wellbeing_request_when_enabled(self):
        self.client.force_login(self.student_user)
        resp = self.client.post(reverse("student_wellbeing"), {
            "preferred_contact": "Email", "message": "I need support."})
        self.assertEqual(resp.status_code, 302)
        req = WellbeingRequest.objects.get(student=self.student)
        self.assertEqual(req.status, WellbeingRequest.Status.SUBMITTED)

    def test_admin_can_review_wellbeing_request(self):
        req = WellbeingRequest.objects.create(student=self.student, message="Need help")
        self.client.force_login(self.admin)
        resp = self.client.post(reverse("wellbeing_request_review_detail", args=[req.pk]), {
            "status": "acknowledged", "staff_note": "Will contact"})
        self.assertEqual(resp.status_code, 302)
        req.refresh_from_db()
        self.assertEqual(req.status, WellbeingRequest.Status.ACKNOWLEDGED)


class StudentFeatureIsolationTests(TestCase):
    def test_student_request_isolated_by_tenant(self):
        from core.models import Institution
        from core.tenancy import use_institution

        inst1 = Institution.objects.create(name="Inst1", slug="inst1-iso", type="college")
        inst2 = Institution.objects.create(name="Inst2", slug="inst2-iso", type="college")
        prog = Programme.objects.create(name="Dip", code="DIPI", level="diploma")
        u1 = User.objects.create_user(username="iso1", password="pw123456", role="student")
        u2 = User.objects.create_user(username="iso2", password="pw123456", role="student")
        with use_institution(inst1):
            s1 = Student.objects.create(user=u1, student_no="I1", status="enrolled", year_or_grade="1", programme=prog)
            req = StudentRequest.objects.create(student=s1, category="other", subject="Help")
        with use_institution(inst2):
            Student.objects.create(user=u2, student_no="I2", status="enrolled", year_or_grade="1", programme=prog)
            # direct access to other tenant object should be blocked by tenant scoping
            self.assertEqual(StudentRequest.objects.filter(pk=req.pk).count(), 0)
        with use_institution(inst1):
            self.assertEqual(StudentRequest.objects.filter(pk=req.pk).count(), 1)


class CalendarExportTests(TestCase):
    def test_student_timetable_ics_exports(self):
        user = User.objects.create_user(username="stu_ics", password="pw123456", role="student")
        programme = Programme.objects.create(name="Dip", code="DIPICS", level="diploma")
        Student.objects.create(user=user, student_no="ICS1", status="enrolled", year_or_grade="1", programme=programme)
        self.client.force_login(user)
        resp = self.client.get(reverse("my_student_timetable_ics"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/calendar", resp["Content-Type"])
        self.assertIn("BEGIN:VCALENDAR", resp.content.decode("utf-8", errors="ignore"))


class StudentMessagingTests(TestCase):
    def setUp(self):
        self.student_user = User.objects.create_user(username="stu_msg", password="pw123456", role="student")
        self.staff = User.objects.create_user(username="staff_msg", password="pw123456", role="lecturer")
        self.other_student = User.objects.create_user(username="stu_other", password="pw123456", role="student")
        self.programme = Programme.objects.create(name="Dip", code="DIPMSG", level="diploma")
        self.student = Student.objects.create(user=self.student_user, student_no="MSG1", status="enrolled", year_or_grade="1", programme=self.programme)

    def test_student_can_send_message_to_staff(self):
        self.client.force_login(self.student_user)
        resp = self.client.post(reverse("student_messages"), {
            "recipient": self.staff.pk, "subject": "Help", "body": "I need help"})
        self.assertEqual(resp.status_code, 302)
        from academics.models import StudentMessageThread
        thread = StudentMessageThread.objects.get(student=self.student)
        self.assertEqual(thread.subject, "Help")
        self.assertEqual(thread.messages.count(), 1)

    def test_student_message_thread_is_private(self):
        from academics.models import StudentMessage, StudentMessageThread
        thread = StudentMessageThread.objects.create(student=self.student, subject="Private", recipient=self.staff)
        StudentMessage.objects.create(thread=thread, sender=self.student_user, body="Secret")
        self.client.force_login(self.other_student)
        resp = self.client.get(reverse("student_message_thread", args=[thread.pk]))
        self.assertEqual(resp.status_code, 404)
