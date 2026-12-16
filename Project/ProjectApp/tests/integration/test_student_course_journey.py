from datetime import time

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from ProjectApp.models import Course, Enrollment, Section, StaffAssignment


PASSWORD = "Safe-password-123"


class StudentCourseJourneyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = User.objects.create_user(
            username="student@example.test",
            email="student@example.test",
            password=PASSWORD,
            role=User.Role.STUDENT,
        )
        cls.other_student = User.objects.create_user(
            username="other@example.test",
            email="other@example.test",
            password=PASSWORD,
            role=User.Role.STUDENT,
        )
        cls.lecturer = User.objects.create_user(
            username="lecturer@example.test",
            email="lecturer@example.test",
            role=User.Role.LECTURER,
            first_name="Ada",
            last_name="Lovelace",
        )
        cls.course = Course.objects.create(
            course_type="CS",
            course_number="361",
            course_name="Software Engineering",
        )
        cls.other_course = Course.objects.create(
            course_type="MATH",
            course_number="240",
            course_name="Discrete Math",
        )
        StaffAssignment.objects.create(
            course=cls.course,
            user=cls.lecturer,
            role=StaffAssignment.Role.INSTRUCTOR,
        )
        cls.section = Section.objects.create(
            course=cls.course,
            section_number="401",
            section_type=Section.Type.LECTURE,
            start_time=time(9, 30),
            end_time=time(10, 45),
            staff=cls.lecturer,
        )
        enrollment = Enrollment.objects.create(course=cls.course, student=cls.student)
        enrollment.sections.add(cls.section)
        Enrollment.objects.create(course=cls.other_course, student=cls.other_student)

    def test_student_login_shows_only_their_enrolled_course_and_sections(self):
        login_response = self.client.post(
            reverse("login"),
            {"email": self.student.email, "password": PASSWORD},
        )

        self.assertRedirects(
            login_response,
            reverse("student_dashboard"),
            fetch_redirect_response=False,
        )
        dashboard_response = self.client.get(reverse("student_dashboard"))

        self.assertEqual(dashboard_response.status_code, 200)
        for text in (
            "CS 361",
            "Software Engineering",
            "Lecture 401",
            "9:30 AM–10:45 AM",
            "Ada (Instructor)",
        ):
            with self.subTest(text=text):
                self.assertContains(dashboard_response, text)
        self.assertNotContains(dashboard_response, "MATH 240")
        self.assertNotContains(dashboard_response, "Discrete Math")

    def test_invalid_login_does_not_grant_access_to_student_dashboard(self):
        login_response = self.client.post(
            reverse("login"),
            {"email": self.student.email, "password": "incorrect-password"},
        )

        self.assertEqual(login_response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertRedirects(
            self.client.get(reverse("student_dashboard")),
            f"/login/?next={reverse('student_dashboard')}",
            fetch_redirect_response=False,
        )
