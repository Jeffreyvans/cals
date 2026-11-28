from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from academics.models import (
    Programme, SchoolSettings, Student, StudentAchievement, StudentGoal,
    StudentRequest, StudyPlanItem, WellbeingRequest,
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
