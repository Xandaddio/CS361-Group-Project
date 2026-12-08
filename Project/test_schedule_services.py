"""Direct tests of the PB-07 / PB-08 rules without HTTP requests."""

from datetime import date, time
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from ... import schedule_services as rules
from ...models import Course, Enrollment, OfficeHour, StaffAssignment
from ...roles import INSTRUCTOR, TA


class DisplayNameTests(SimpleTestCase):
    def test_uses_the_full_name_when_there_is_one(self):
        user = get_user_model()(username="a@example.test", first_name="Ada", last_name="Lovelace")
        self.assertEqual(rules.display_name(user), "Ada Lovelace")

    def test_falls_back_to_the_username_without_a_name(self):
        self.assertEqual(rules.display_name(get_user_model()(username="a@example.test")), "a@example.test")


class ScheduleRuleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        def make(name, role, **extra):
            email = f"{name.lower()}@example.test"
            return User.objects.create_user(username=email, email=email, first_name=name, role=role, **extra)

        cls.admin = make("Boss", User.Role.ADMIN)
        cls.instructor = make("Ada", User.Role.LECTURER)
        cls.ta = make("Grace", User.Role.TA)
        cls.student = make("Charles", User.Role.STUDENT)
        cls.inactive_ta = make("Ivan", User.Role.TA, is_active=False)
        cls.course = Course.objects.create(course_number="CS361", course_name="Software Engineering")
        cls.other_course = Course.objects.create(course_number="CS337", course_name="Data Structures")

    def test_find_user_returns_none_for_blank_invalid_or_unknown_ids(self):
        for value in ("", "abc", None, 999999):
            with self.subTest(value=value):
                self.assertIsNone(rules.find_user(value))
        self.assertEqual(rules.find_user(self.ta.pk), self.ta)

    def test_staff_accounts_are_only_instructors_and_tas(self):
        self.assertCountEqual(rules.staff_accounts(), [self.instructor, self.ta, self.inactive_ta])

    def test_assignable_staff_excludes_inactive_assigned_and_non_staff_accounts(self):
        StaffAssignment.objects.create(course=self.course, user=self.instructor, role=INSTRUCTOR)

        self.assertEqual(list(rules.assignable_staff(self.course)), [self.ta])
        self.assertCountEqual(rules.assignable_staff(self.other_course), [self.instructor, self.ta])

    def test_valid_assignment_has_no_errors(self):
        self.assertEqual(rules.assignment_errors(self.course, self.ta, TA), [])
        self.assertEqual(rules.assignment_errors(self.course, self.instructor, INSTRUCTOR), [])

    def test_invalid_role_or_missing_user_is_reported(self):
        self.assertEqual(rules.assignment_errors(self.course, self.ta, "Student"), ["Select a valid role."])
        self.assertEqual(rules.assignment_errors(self.course, None, TA), ["Select a valid staff account."])

    def test_duplicate_assignment_is_reported(self):
        StaffAssignment.objects.create(course=self.course, user=self.ta, role=TA)

        self.assertIn("already assigned", rules.assignment_errors(self.course, self.ta, TA)[0])

    def test_second_instructor_is_reported(self):
        StaffAssignment.objects.create(course=self.course, user=self.instructor, role=INSTRUCTOR)
        other = get_user_model().objects.create_user(username="alan@example.test", email="alan@example.test", role="lecturer")

        self.assertEqual(rules.assignment_errors(self.course, other, INSTRUCTOR), ["This course already has an instructor."])

    def test_wrong_role_and_inactive_accounts_are_reported(self):
        cases = [(self.ta, INSTRUCTOR), (self.instructor, TA), (self.student, TA), (self.inactive_ta, TA)]
        for user, role in cases:
            with self.subTest(user=user.first_name, role=role):
                self.assertEqual(rules.assignment_errors(self.course, user, role), [f"Select an active {role} account."])

    def test_schedule_viewer_levels(self):
        StaffAssignment.objects.create(course=self.course, user=self.ta, role=TA)
        Enrollment.objects.create(course=self.course, student=self.student)

        self.assertEqual(rules.schedule_viewer(self.admin, self.course), "admin")
        self.assertEqual(rules.schedule_viewer(self.ta, self.course), "staff")
        self.assertEqual(rules.schedule_viewer(self.student, self.course), "student")
        self.assertIsNone(rules.schedule_viewer(self.instructor, self.course))
        self.assertIsNone(rules.schedule_viewer(self.student, self.other_course))

    def test_limit_to_dates_is_inclusive_and_either_end_is_optional(self):
        assignment = StaffAssignment.objects.create(course=self.course, user=self.ta, role=TA)
        for day in (1, 5, 9):
            OfficeHour.objects.create(assignment=assignment, date=date(2026, 12, day), start_time=time(9), end_time=time(10), location="Room")
        hours = OfficeHour.objects.all()

        self.assertEqual(rules.limit_to_dates(hours).count(), 3)
        self.assertEqual(rules.limit_to_dates(hours, date(2026, 12, 5)).count(), 2)
        self.assertEqual(rules.limit_to_dates(hours, to_date=date(2026, 12, 5)).count(), 2)
        self.assertEqual(rules.limit_to_dates(hours, date(2026, 12, 5), date(2026, 12, 5)).count(), 1)


class AssignmentErrorsWithMocksTests(SimpleTestCase):
    """assignment_errors() in isolation: the course and user are mocks, so no database is used."""

    def course(self, already_assigned=False, has_instructor=False):
        course = MagicMock()
        course.staff_assignments.filter.side_effect = lambda **kwargs: MagicMock(
            exists=MagicMock(return_value=already_assigned if "user" in kwargs else has_instructor)
        )
        return course

    def user(self):
        user = MagicMock()
        user.get_full_name.return_value = "Grace Hopper"
        return user

    @patch.object(rules, "can_fill_staff_role", return_value=True)
    def test_allows_an_eligible_unassigned_account(self, _can_fill):
        self.assertEqual(rules.assignment_errors(self.course(), self.user(), TA), [])

    @patch.object(rules, "can_fill_staff_role", return_value=True)
    def test_reports_an_account_already_on_the_course(self, _can_fill):
        errors = rules.assignment_errors(self.course(already_assigned=True), self.user(), TA)

        self.assertEqual(errors, ["Grace Hopper is already assigned to this course."])

    @patch.object(rules, "can_fill_staff_role", return_value=True)
    def test_reports_a_second_instructor_only_for_the_instructor_role(self, _can_fill):
        course = self.course(has_instructor=True)

        self.assertEqual(rules.assignment_errors(course, self.user(), INSTRUCTOR), ["This course already has an instructor."])
        self.assertEqual(rules.assignment_errors(course, self.user(), TA), [])

    @patch.object(rules, "can_fill_staff_role", return_value=False)
    def test_defers_the_role_check_to_can_fill_staff_role(self, can_fill):
        user = self.user()

        errors = rules.assignment_errors(self.course(), user, TA)

        can_fill.assert_called_once_with(user, TA)
        self.assertEqual(errors, ["Select an active TA account."])
