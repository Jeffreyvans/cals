"""Every role's dashboard renders real data from the database.

The redesign replaced the single "Role dashboard" heading with a workspace
that changes with the signed-in person. These tests sign in as each real role
and check the page that role actually lands on:

* the page returns 200 (or a deliberate 403 when the role lacks the code);
* the heading and the stat cards match the role, not a generic placeholder;
* icons come from the local Lucide registry and no emoji slips through;
* every chart's labels and values agree with an independent query against the
  database, so a chart can never show an invented number;
* the table fallback carries the same figures;
* low-data mode hides the canvas but keeps the table;
* the sections that need finance, records or at-risk rights only appear for
  roles that really hold those permission codes.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from decimal import Decimal
from html import unescape

from django.contrib.auth import get_user_model
from django.db.models import Count, Sum
from django.db.models.functions import TruncMonth
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from academics.models import (
    AcademicYear,
    Activity,
    Announcement,
    Attendance,
    CalendarEvent,
    Course,
    Enrollment,
    Guardian,
    Programme,
    Student,
    Term,
    TimetableEntry,
)
from accounts.models import UserPreference
from core.icons import has_emoji
from core.models import Institution
from core.roles import ensure_roles
from core.tenancy import use_institution
from finance.models import Invoice, Payment
from platform_admin.models import (
    AccessRequest,
    InstitutionApplication,
    PlatformRequest,
)
from platform_admin.services import ensure_platform_staff

User = get_user_model()


class RoleDashboardFixture(TestCase):
    """One institution with a representative account and data for each role."""

    @classmethod
    def setUpTestData(cls):
        cls.institution = Institution.objects.create(
            name="Vanpere Test College",
            slug="vanpere-test",
            type="college",
            currency="$",
        )
        cls.roles = ensure_roles(cls.institution)

        cls.users = {}
        for role in (
            "admin",
            "registrar",
            "bursar",
            "accountant",
            "lecturer",
            "student",
            "parent",
            "staff",
        ):
            cls.users[role] = User.objects.create_user(
                username=f"role_{role}",
                password="pw123456",
                role=role,
                institution=cls.institution,
                first_name=role.title(),
                last_name="Account",
            )

        # Assign the data-driven role as well as the legacy role name, so the
        # test covers accounts created through the current user screen.
        for role, user in cls.users.items():
            if role == "staff":
                # A generic staff account intentionally has no role row and no
                # dashboard permission.
                continue
            role_code = {
                "admin": "institution_admin",
                "accountant": "accountant",
            }.get(role, role)
            user.primary_role = cls.roles[role_code]
            user.save(update_fields=["primary_role"])

        cls.student_user = cls.users["student"]
        cls.student_user.first_name = "Ada"
        cls.student_user.last_name = "Moyo"
        cls.student_user.save(update_fields=["first_name", "last_name"])

        cls.second_student_user = User.objects.create_user(
            username="role_student_two",
            password="pw123456",
            role="student",
            institution=cls.institution,
            first_name="Tariro",
            last_name="Banda",
        )

        with use_institution(cls.institution):
            cls.programme = Programme.objects.create(
                name="Diploma in Information Technology",
                code="DIT-VP",
                level="diploma",
                tuition_fee=Decimal("500.00"),
            )
            cls.year = AcademicYear.objects.create(
                name="2026",
                start_date=date(2026, 1, 1),
                end_date=date(2026, 12, 31),
                is_current=True,
            )
            cls.term = Term.objects.create(
                academic_year=cls.year,
                name="Term 1",
                start_date=date(2026, 1, 12),
                end_date=date(2026, 4, 10),
                is_current=True,
            )
            cls.course = Course.objects.create(
                code="IT101-VP",
                title="Web Development",
                programme=cls.programme,
                lecturer=cls.users["lecturer"],
            )
            cls.student = Student.objects.create(
                user=cls.student_user,
                student_no="VP001",
                status=Student.Status.ACTIVE,
                year_or_grade="1",
                programme=cls.programme,
            )
            cls.second_student = Student.objects.create(
                user=cls.second_student_user,
                student_no="VP002",
                status=Student.Status.ACTIVE,
                year_or_grade="1",
                programme=cls.programme,
            )
            cls.enrollment = Enrollment.objects.create(
                student=cls.student,
                course=cls.course,
                term=cls.term,
            )
            Enrollment.objects.create(
                student=cls.second_student,
                course=cls.course,
                term=cls.term,
            )

            cls.invoice = Invoice.objects.create(
                student=cls.student,
                description="Term 1 tuition",
                amount=Decimal("200.00"),
                due_date=timezone.localdate(),
                term=cls.term,
            )
            cls.payment = Payment.objects.create(
                invoice=cls.invoice,
                amount=Decimal("50.00"),
                received_by=cls.users["bursar"],
            )

            for offset, status in enumerate(
                (
                    Attendance.Status.PRESENT,
                    Attendance.Status.PRESENT,
                    Attendance.Status.PRESENT,
                    Attendance.Status.ABSENT,
                )
            ):
                Attendance.objects.create(
                    enrollment=cls.enrollment,
                    date=date(2026, 2, 2) + timedelta(days=offset),
                    status=status,
                    recorded_by=cls.users["lecturer"],
                )

            cls.lesson = TimetableEntry.objects.create(
                academic_year=cls.year,
                term=cls.term,
                day=1,
                start_time="08:00",
                end_time="09:00",
                course=cls.course,
                lecturer=cls.users["lecturer"],
                venue="Room 4",
            )
            cls.assignment = Activity.objects.create(
                student=cls.student,
                course=cls.course,
                kind=Activity.Kind.ASSIGN,
                title="Essay on markets",
                date=timezone.localdate(),
                due_date=timezone.localdate() + timedelta(days=7),
                created_by=cls.users["lecturer"],
            )
            Guardian.objects.create(
                parent=cls.users["parent"],
                student=cls.student,
                relationship="Mother",
                can_view_finance=True,
            )
            Announcement.objects.create(
                title="Welcome to the new term",
                body="Teaching starts on Monday.",
                audience="all",
                posted_by=cls.users["admin"],
            )
            CalendarEvent.objects.create(
                title="Open day",
                kind=CalendarEvent.Kind.EVENT,
                starts_on=timezone.localdate() + timedelta(days=5),
                detail="Main hall",
            )

    def login(self, role):
        self.client.force_login(self.users[role])
        return self.users[role]

    # ---------- shared assertions ----------

    def assert_page_uses_brand_icons(self, html, stems):
        for stem in stems:
            self.assertIn(
                f'data-icon="{stem}"',
                html,
                f"expected the {stem} Lucide icon on the page",
            )
        self.assertFalse(
            has_emoji(html),
            "a rendered dashboard must not contain emoji",
        )

    def chart_section(self, html, chart_id):
        match = re.search(
            r'<section class="chart-card"[^>]*data-chart-card="'
            + re.escape(chart_id)
            + r'".*?</section>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(match, f"chart {chart_id!r} is missing")
        return match.group(0)

    def chart_payload(self, html, chart_id):
        section = self.chart_section(html, chart_id)

        def attribute(name):
            found = re.search(
                rf'data-chart-{name}="([^"]*)"', section, re.DOTALL
            )
            self.assertIsNotNone(found, f"{chart_id} has no {name} data")
            return unescape(found.group(1))

        return json.loads(attribute("labels")), json.loads(attribute("values")), section

    def stat_value(self, html, label):
        match = re.search(
            r'<article class="stat-card[^"]*">.*?'
            r'<span class="stat-label">'
            + re.escape(label)
            + r'</span>\s*<span class="stat-value">(.*?)</span>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(match, f"stat card {label!r} is missing")
        return unescape(re.sub(r"<[^>]+>", "", match.group(1))).strip()


class RoleDashboardContentTests(RoleDashboardFixture):
    def test_each_role_lands_on_the_right_dashboard_and_heading(self):
        expected = {
            "admin": "Institution overview",
            "registrar": "Records and enrolment",
            "bursar": "Finance overview",
            "accountant": "Finance overview",
            "lecturer": "My teaching",
            "student": "Hello, Ada",
            "parent": "My children",
            "staff": "Overview",
        }
        for role, heading in expected.items():
            with self.subTest(role=role):
                self.login(role)
                response = self.client.get(reverse("dashboard"), follow=True)
                self.assertEqual(response.status_code, 200)
                html = response.content.decode("utf-8")
                self.assertIn(f"<h1>{heading}</h1>", html)
                self.assertFalse(has_emoji(html), role)

    def test_the_staff_dashboard_shows_finance_only_to_finance_roles(self):
        self.login("bursar")
        html = self.client.get(reverse("dashboard")).content.decode("utf-8")
        self.assertIn('data-chart-card="staffCollectionsChart"', html)
        self.assertNotIn('data-chart-card="staffClassesChart"', html)
        self.assertNotIn("Active students by class", html)

        self.login("registrar")
        html = self.client.get(reverse("dashboard")).content.decode("utf-8")
        self.assertIn('data-chart-card="staffClassesChart"', html)
        self.assertNotIn('data-chart-card="staffCollectionsChart"', html)
        self.assertNotIn("Collections, last six months", html)

        self.login("staff")
        html = self.client.get(reverse("dashboard")).content.decode("utf-8")
        self.assertNotIn("Money this term", html)
        self.assertNotIn('data-chart-card="staffCollectionsChart"', html)
        self.assertNotIn('data-chart-card="staffClassesChart"', html)

    def test_the_role_dashboard_permission_gate_matches_the_catalogue(self):
        allowed = ("admin", "registrar", "bursar", "accountant", "lecturer")
        denied = ("student", "parent", "staff")
        for role in allowed:
            with self.subTest(role=role):
                self.login(role)
                response = self.client.get(reverse("role_dashboard"))
                self.assertEqual(response.status_code, 200)
        for role in denied:
            with self.subTest(role=role):
                self.login(role)
                response = self.client.get(reverse("role_dashboard"))
                self.assertEqual(response.status_code, 403)

    def test_at_risk_section_follows_the_at_risk_permission(self):
        for role in ("admin", "registrar"):
            with self.subTest(role=role):
                self.login(role)
                html = self.client.get(reverse("role_dashboard")).content.decode("utf-8")
                self.assertIn("At-risk students", html)

        for role in ("bursar", "accountant", "lecturer"):
            with self.subTest(role=role):
                self.login(role)
                html = self.client.get(reverse("role_dashboard")).content.decode("utf-8")
                self.assertNotIn("At-risk students", html)

    def test_each_dashboard_uses_registry_icons(self):
        pages = {
            "admin": (
                "role_dashboard",
                ("graduation-cap", "banknote", "trending-up", "check-check"),
            ),
            "staff": ("dashboard", ("graduation-cap", "banknote", "book-open")),
            "lecturer": (
                "lecturer_portal",
                ("book-open", "library", "calendar-days", "clipboard-list"),
            ),
            "student": (
                "student_portal",
                ("banknote", "check-check", "book-open", "clipboard-list"),
            ),
            "parent": ("parent_portal", ("users", "banknote", "megaphone")),
        }
        for role, (url_name, stems) in pages.items():
            with self.subTest(role=role):
                self.login(role)
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200)
                self.assert_page_uses_brand_icons(
                    response.content.decode("utf-8"), stems
                )


class DashboardFigureTests(RoleDashboardFixture):
    def test_role_dashboard_stat_cards_and_charts_match_the_database(self):
        self.login("admin")
        html = self.client.get(reverse("role_dashboard")).content.decode("utf-8")

        active_students = Student.objects.filter(status=Student.Status.ACTIVE).count()
        self.assertEqual(self.stat_value(html, "Active students"), str(active_students))

        billed, paid, waived = (
            Decimal("200.00"),
            Decimal("50.00"),
            Decimal("0.00"),
        )
        outstanding = billed - paid - waived
        collection_rate = round(paid * 100 / (billed - waived), 1)
        self.assertEqual(
            self.stat_value(html, "Fees outstanding"),
            f"${outstanding:,.2f}",
        )
        self.assertEqual(
            self.stat_value(html, "Collection rate"), f"{collection_rate}%"
        )
        self.assertEqual(self.stat_value(html, "Attendance"), "75.0%")

        class_rows = list(
            Student.objects.filter(status=Student.Status.ACTIVE)
            .values("school_class__name", "year_or_grade")
            .annotate(total=Count("id"))
            .order_by("-total")[:8]
        )
        expected_class_labels = [
            row["school_class__name"] or f"Year {row['year_or_grade']}"
            for row in class_rows
        ]
        expected_class_values = [row["total"] for row in class_rows]
        labels, values, classes_section = self.chart_payload(html, "classesChart")
        self.assertEqual(labels, expected_class_labels)
        self.assertEqual(values, expected_class_values)
        self.assertIn("Year 1", classes_section)
        for count in expected_class_values:
            self.assertIn(f"<td>{count}</td>", classes_section)

        since = timezone.localdate() - timedelta(days=180)
        monthly = list(
            Payment.objects.filter(paid_on__date__gte=since)
            .annotate(month=TruncMonth("paid_on"))
            .values("month")
            .annotate(total=Sum("amount"))
            .order_by("month")
        )
        expected_month_labels = [
            row["month"].strftime("%b %Y") for row in monthly
        ]
        expected_month_values = [float(row["total"]) for row in monthly]
        labels, values, collections_section = self.chart_payload(
            html, "collectionsChart"
        )
        self.assertEqual(labels, expected_month_labels)
        self.assertEqual(values, expected_month_values)
        self.assertIn("$50.00", collections_section)
        for label in expected_month_labels:
            self.assertIn(label, collections_section)

    def test_student_portal_counts_and_attendance_chart_match_the_database(self):
        self.login("student")
        html = self.client.get(reverse("student_portal")).content.decode("utf-8")

        self.assertEqual(self.stat_value(html, "Balance"), "$150.00")
        self.assertEqual(self.stat_value(html, "Attendance"), "75%")
        self.assertEqual(self.stat_value(html, "Courses"), "1")
        self.assertEqual(self.stat_value(html, "Assignments due"), "1")

        sessions = Attendance.objects.filter(
            enrollment__student=self.student
        ).count()
        present = Attendance.objects.filter(
            enrollment__student=self.student, present=True
        ).count()
        expected_rate = round(present * 100 / sessions)
        labels, values, section = self.chart_payload(html, "attendanceChart")
        self.assertEqual(labels, ["Term 1"])
        self.assertEqual(values, [float(expected_rate)])
        self.assertIn("Term 1", section)
        self.assertIn(f"{expected_rate}%", section)

    def test_lecturer_portal_counts_match_the_database(self):
        self.login("lecturer")
        html = self.client.get(reverse("lecturer_portal")).content.decode("utf-8")

        self.assertEqual(
            self.stat_value(html, "Courses"),
            str(Course.objects.filter(lecturer=self.users["lecturer"]).count()),
        )
        self.assertEqual(
            self.stat_value(html, "Lessons"),
            str(
                TimetableEntry.objects.filter(
                    lecturer=self.users["lecturer"], term=self.term
                ).count()
            ),
        )
        self.assertEqual(
            self.stat_value(html, "Assignments"),
            str(
                Activity.objects.filter(
                    created_by=self.users["lecturer"], kind=Activity.Kind.ASSIGN
                ).count()
            ),
        )
        self.assertIn("Essay on markets", html)

    def test_parent_portal_counts_and_child_page_match_the_database(self):
        self.login("parent")
        html = self.client.get(reverse("parent_portal")).content.decode("utf-8")

        self.assertEqual(self.stat_value(html, "Children"), "1")
        self.assertEqual(self.stat_value(html, "Fees owed"), "$150.00")
        self.assertIn("Ada Moyo", html)

        response = self.client.get(reverse("child_detail", args=[self.student.pk]))
        self.assertEqual(response.status_code, 200)
        child_html = response.content.decode("utf-8")
        self.assertIn("Ada Moyo", child_html)
        self.assertFalse(has_emoji(child_html))

    def test_low_data_hides_charts_but_keeps_the_table_fallback(self):
        UserPreference.objects.create(user=self.users["admin"], low_data=True)
        self.login("admin")
        html = self.client.get(reverse("role_dashboard")).content.decode("utf-8")

        expected_tables = {
            "collectionsChart": ("collectionsTable", ("Dec 2026", "$50.00")),
            "classesChart": ("classesTable", ("Year 1", "<td>2</td>")),
        }
        for chart_id, (table_id, table_text) in expected_tables.items():
            with self.subTest(chart=chart_id):
                section = self.chart_section(html, chart_id)
                self.assertNotIn("<canvas", section)
                self.assertNotIn("data-chart-labels", section)
                self.assertIn("low-data mode", section)
                self.assertIn(f'id="{table_id}"', section)
                for text in table_text:
                    self.assertIn(text, section)


class PlatformDashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.platform_user = User.objects.create_user(
            username="platform_dashboard",
            password="pw123456",
            role="admin",
            is_platform_admin=True,
        )
        ensure_platform_staff(
            cls.platform_user, role_code="main_admin", is_main_admin=True
        )
        cls.institution_user = User.objects.create_user(
            username="institution_dashboard",
            password="pw123456",
            role="admin",
        )
        cls.applications = [
            InstitutionApplication.objects.create(
                reference=f"APP-VP-{index}",
                status=status,
                institution_name=f"Applicant {index}",
                institution_type="college",
                town="Harare",
                contact_person="Test Contact",
                phone="+263 700 000 000",
                email=f"applicant{index}@example.com",
                agreed_to_terms=True,
            )
            for index, status in enumerate(
                (
                    InstitutionApplication.Status.SUBMITTED,
                    InstitutionApplication.Status.SUBMITTED,
                    InstitutionApplication.Status.UNDER_REVIEW,
                    InstitutionApplication.Status.APPROVED,
                ),
                start=1,
            )
        ]

    def login(self):
        self.client.force_login(self.platform_user)

    def chart_payload(self, html, chart_id):
        match = re.search(
            r'<section class="chart-card"[^>]*data-chart-card="'
            + re.escape(chart_id)
            + r'".*?</section>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(match)
        section = match.group(0)

        def attribute(name):
            found = re.search(
                rf'data-chart-{name}="([^"]*)"', section, re.DOTALL
            )
            self.assertIsNotNone(found)
            return unescape(found.group(1))

        return json.loads(attribute("labels")), json.loads(attribute("values")), section

    def stat_value(self, html, label):
        match = re.search(
            r'<article class="stat-card[^"]*">.*?'
            r'<span class="stat-label">'
            + re.escape(label)
            + r'</span>\s*<span class="stat-value">(.*?)</span>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(match, label)
        return unescape(re.sub(r"<[^>]+>", "", match.group(1))).strip()

    def test_platform_dashboard_counts_and_application_chart_match_the_database(self):
        self.login()
        response = self.client.get(reverse("platform_admin:dashboard"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")

        institutions = Institution.objects.filter(deleted_at__isnull=True)
        self.assertEqual(
            self.stat_value(html, "Institutions"), str(institutions.count())
        )
        self.assertEqual(
            self.stat_value(html, "Active institutions"),
            str(institutions.filter(is_active=True).count()),
        )
        self.assertEqual(
            self.stat_value(html, "Suspended"),
            str(institutions.filter(suspended_at__isnull=False).count()),
        )
        self.assertEqual(
            self.stat_value(html, "Open applications"),
            str(
                InstitutionApplication.objects.filter(
                    status__in=[
                        InstitutionApplication.Status.SUBMITTED,
                        InstitutionApplication.Status.UNDER_REVIEW,
                        InstitutionApplication.Status.MORE_INFORMATION_NEEDED,
                    ]
                ).count()
            ),
        )
        self.assertEqual(
            self.stat_value(html, "Consent requests"),
            str(
                AccessRequest.objects.filter(
                    status=AccessRequest.Status.PENDING
                ).count()
            ),
        )
        self.assertEqual(
            self.stat_value(html, "Platform requests"),
            str(
                PlatformRequest.objects.filter(
                    status=PlatformRequest.Status.OPEN
                ).count()
            ),
        )

        rows = list(
            InstitutionApplication.objects.values("status")
            .annotate(total=Count("id"))
            .order_by("status")
        )
        expected_labels = [
            dict(InstitutionApplication.Status.choices).get(
                row["status"], row["status"]
            )
            for row in rows
        ]
        expected_values = [row["total"] for row in rows]
        labels, values, section = self.chart_payload(html, "applicationsChart")
        self.assertEqual(labels, expected_labels)
        self.assertEqual(values, expected_values)
        self.assertIn("Submitted", section)
        self.assertIn("<td>2</td>", section)

        self.assertIn("APP-VP-1", html)
        for stem in (
            "school",
            "circle-check",
            "triangle-alert",
            "clipboard-list",
            "key-round",
            "message-square",
        ):
            self.assertIn(f'data-icon="{stem}"', html)
        self.assertFalse(has_emoji(html))

    def test_a_school_user_cannot_reach_the_platform_dashboard(self):
        self.client.force_login(self.institution_user)
        response = self.client.get(reverse("platform_admin:dashboard"))
        self.assertEqual(response.status_code, 404)
