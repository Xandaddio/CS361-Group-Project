"""Acceptance scenarios for PB-07: administrators assign Instructors and TAs to courses."""

from datetime import date, time

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from ...models import Availability, Course, OfficeHour, Reservation, StaffAssignment


class StaffAssignmentWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        def make(name, role, **extra):
            email = f"{name.lower()}@example.test"
            return User.objects.create_user(username=email, email=email, first_name=name, role=role, **extra)

        cls.admin = make("Boss", User.Role.ADMIN)
        cls.instructor = make("Ada", User.Role.LECTURER)
        cls.other_instructor = make("Alan", User.Role.LECTURER)
        cls.ta = make("Grace", User.Role.TA)
        cls.other_ta = make("Linus", User.Role.TA)
        cls.student = make("Charles", User.Role.STUDENT)
        cls.inactive_ta = make("Ivan", User.Role.TA, is_active=False)
        cls.course = Course.objects.create(course_number="CS361", course_name="Software Engineering")
        cls.other_course = Course.objects.create(course_number="CS337", course_name="Data Structures")
        cls.instructor_assignment = StaffAssignment.objects.create(course=cls.course, user=cls.instructor, role="Instructor")

    def setUp(self):
        self.client.force_login(self.admin)

    def url(self, course=None):
        return reverse("courses:assignments", args=[(course or self.course).pk])

    def add(self, user, role, course=None):
        return self.client.post(self.url(course), {"action": "add", "user": user.pk, "role": role}, follow=True)

    def remove(self, assignment, course=None):
        return self.client.post(self.url(course), {"action": "remove", "assignment": assignment.pk}, follow=True)

    def record_snapshot(self):
        models = (Course, StaffAssignment, Availability, OfficeHour, Reservation, get_user_model())
        snapshot = {model.__name__: list(model.objects.order_by("pk").values()) for model in models}
        for row in snapshot["User"]:
            row.pop("last_login", None)
        return snapshot

    def assert_rejected(self, payload, course=None):
        before = self.record_snapshot()
        response = self.client.post(self.url(course), payload, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(before, self.record_snapshot())
        return response

    def test_page_lists_only_active_instructor_and_ta_accounts_as_choices(self):
        response = self.client.get(self.url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Alan")
        self.assertContains(response, "Grace")
        self.assertNotContains(response, "Charles")
        self.assertNotContains(response, "Ivan")

    def test_page_shows_only_this_courses_current_staff(self):
        StaffAssignment.objects.create(course=self.other_course, user=self.inactive_ta, role="TA")

        response = self.client.get(self.url())

        self.assertContains(response, "Ada")
        self.assertNotContains(response, "Ivan")

    def test_assign_ta_to_a_course(self):
        response = self.add(self.ta, "TA")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(StaffAssignment.objects.filter(course=self.course, user=self.ta, role="TA").exists())

    def test_assign_instructor_to_a_course_without_one(self):
        self.add(self.other_instructor, "Instructor", self.other_course)

        self.assertTrue(StaffAssignment.objects.filter(course=self.other_course, user=self.other_instructor, role="Instructor").exists())

    def test_new_assignment_is_displayed_on_the_course_detail_page(self):
        self.add(self.ta, "TA")

        self.assertContains(self.client.get(reverse("courses:detail", args=[self.course.pk])), "Grace")

    def test_same_staff_member_can_be_assigned_to_different_courses(self):
        self.add(self.ta, "TA")
        self.add(self.ta, "TA", self.other_course)

        self.assertEqual(StaffAssignment.objects.filter(user=self.ta).count(), 2)

    def test_course_cannot_get_a_second_instructor(self):
        self.assert_rejected({"action": "add", "user": self.other_instructor.pk, "role": "Instructor"})

    def test_duplicate_assignment_is_rejected(self):
        self.add(self.ta, "TA")

        self.assert_rejected({"action": "add", "user": self.ta.pk, "role": "TA"})

    def test_account_role_must_match_the_selected_assignment_role(self):
        cases = [("ta as instructor", self.ta, "Instructor"), ("instructor as ta", self.other_instructor, "TA"), ("student as ta", self.student, "TA"), ("student as instructor", self.student, "Instructor")]
        for label, user, role in cases:
            with self.subTest(case=label):
                self.assert_rejected({"action": "add", "user": user.pk, "role": role}, self.other_course)

    def test_inactive_account_cannot_be_assigned(self):
        self.assert_rejected({"action": "add", "user": self.inactive_ta.pk, "role": "TA"})

    def test_missing_unknown_or_invalid_user_or_role_is_rejected(self):
        cases = [
            {"action": "add", "user": "", "role": "TA"},
            {"action": "add", "user": 999999, "role": "TA"},
            {"action": "add", "user": "abc", "role": "TA"},
            {"action": "add", "user": self.ta.pk, "role": ""},
            {"action": "add", "user": self.ta.pk, "role": "Student"},
            {"action": "add", "user": self.ta.pk},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                self.assert_rejected(payload)

    def test_unknown_or_missing_action_changes_nothing(self):
        before = self.record_snapshot()
        for action in ("", "delete", "ADD", "update"):
            with self.subTest(action=action):
                self.client.post(self.url(), {"action": action, "user": self.ta.pk, "role": "TA", "assignment": self.instructor_assignment.pk}, follow=True)
                self.assertEqual(before, self.record_snapshot())

    def test_remove_assignment_also_removes_its_availability_hours_and_reservations(self):
        assignment = StaffAssignment.objects.create(course=self.course, user=self.ta, role="TA")
        elsewhere = StaffAssignment.objects.create(course=self.other_course, user=self.ta, role="TA")
        Availability.objects.create(assignment=assignment, date=date(2026, 12, 1), start_time=time(10), end_time=time(11), location="EMS E180")
        hour = OfficeHour.objects.create(assignment=assignment, date=date(2026, 12, 1), start_time=time(12), end_time=time(13), location="EMS E180")
        Reservation.objects.create(office_hour=hour, student=self.student)

        response = self.remove(assignment)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(StaffAssignment.objects.filter(pk=assignment.pk).exists())
        self.assertTrue(StaffAssignment.objects.filter(pk=elsewhere.pk).exists())
        self.assertTrue(StaffAssignment.objects.filter(pk=self.instructor_assignment.pk).exists())
        self.assertEqual((Availability.objects.count(), OfficeHour.objects.count(), Reservation.objects.count()), (0, 0, 0))
        self.assertNotContains(self.client.get(reverse("courses:detail", args=[self.course.pk])), "Grace")

    def test_cannot_remove_assignment_belonging_to_another_course(self):
        elsewhere = StaffAssignment.objects.create(course=self.other_course, user=self.ta, role="TA")

        self.assert_rejected({"action": "remove", "assignment": elsewhere.pk})

    def test_removing_unknown_or_missing_assignment_changes_nothing(self):
        for value in (999999, "abc", ""):
            with self.subTest(assignment=value):
                self.assert_rejected({"action": "remove", "assignment": value})

    def test_only_administrators_can_open_or_change_assignments(self):
        User = get_user_model()
        staff_instructor = User.objects.create_user(username="stan@example.test", email="stan@example.test", role=User.Role.LECTURER, is_staff=True)
        before = self.record_snapshot()
        for label, user in (("instructor", self.instructor), ("ta", self.ta), ("student", self.student), ("is_staff instructor", staff_instructor)):
            with self.subTest(user=label):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.url()).status_code, 403)
                self.assertEqual(self.client.post(self.url(), {"action": "add", "user": self.ta.pk, "role": "TA"}).status_code, 403)
                self.assertEqual(self.client.post(self.url(), {"action": "remove", "assignment": self.instructor_assignment.pk}).status_code, 403)
                self.assertEqual(before, self.record_snapshot())

    def test_anonymous_get_and_post_redirect_to_login_without_changes(self):
        self.client.logout()
        before = self.record_snapshot()
        for method in (self.client.get, self.client.post):
            with self.subTest(method=method.__name__):
                self.assertRedirects(method(self.url()), f"{reverse('login')}?next={self.url()}", fetch_redirect_response=False)
        self.assertEqual(before, self.record_snapshot())

    def test_post_without_csrf_token_is_rejected_and_changes_nothing(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)
        before = self.record_snapshot()

        response = csrf_client.post(self.url(), {"action": "add", "user": self.ta.pk, "role": "TA"})

        self.assertEqual(response.status_code, 403)
        self.assertEqual(before, self.record_snapshot())

    def test_page_for_a_missing_course_returns_not_found(self):
        self.assertEqual(self.client.get(reverse("courses:assignments", args=[999999])).status_code, 404)
