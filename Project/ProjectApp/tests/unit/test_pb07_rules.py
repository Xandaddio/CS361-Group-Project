"""PB-07 rules: which staff accounts may be given a section, and how the assignment is saved."""

from datetime import time
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from ... import section_staff_services as rules
from ...models import Course, Section


class SectionAssignmentErrorsWithMocksTests(SimpleTestCase):
    """section_assignment_errors() in isolation: course, section and user are mocks (no database)."""

    def objects(self, section_course_id=1, section_staff_id=None):
        course = MagicMock(pk=1)
        section = MagicMock(course_id=section_course_id, staff_id=section_staff_id, section_number="801")
        user = MagicMock(pk=7)
        user.get_full_name.return_value = "Grace Hopper"
        return course, section, user

    @patch.object(rules, "is_active_staff", return_value=True)
    def test_allows_an_active_staff_account_on_a_section_of_the_course(self, _is_staff):
        self.assertEqual(rules.section_assignment_errors(*self.objects()), [])

    def test_missing_or_foreign_section_is_reported(self):
        course, _section, user = self.objects()
        foreign = self.objects(section_course_id=2)[1]

        self.assertEqual(rules.section_assignment_errors(course, None, user), ["Select a valid section."])
        self.assertEqual(rules.section_assignment_errors(course, foreign, user), ["Select a valid section."])

    def test_missing_user_is_reported(self):
        course, section, _user = self.objects()

        self.assertEqual(rules.section_assignment_errors(course, section, None), ["Select a valid staff account."])

    @patch.object(rules, "is_active_staff", return_value=False)
    def test_defers_the_eligibility_check_to_is_active_staff(self, is_staff):
        course, section, user = self.objects()

        errors = rules.section_assignment_errors(course, section, user)

        is_staff.assert_called_once_with(user)
        self.assertEqual(errors, ["Select an active Instructor or TA account."])

    @patch.object(rules, "is_active_staff", return_value=True)
    def test_reports_the_person_already_on_the_section(self, _is_staff):
        course, section, user = self.objects(section_staff_id=7)

        self.assertEqual(rules.section_assignment_errors(course, section, user), ["Grace Hopper is already assigned to section 801."])


class DisplayNameTests(SimpleTestCase):
    def test_uses_the_full_name_when_there_is_one(self):
        user = get_user_model()(username="a@example.test", first_name="Ada", last_name="Lovelace")
        self.assertEqual(rules.display_name(user), "Ada Lovelace")

    def test_falls_back_to_the_username_without_a_name(self):
        self.assertEqual(rules.display_name(get_user_model()(username="a@example.test")), "a@example.test")


class SectionStaffRulesTests(TestCase):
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
        cls.course = Course.objects.create(course_type="CS", course_number="361", course_name="Software Engineering")
        cls.other_course = Course.objects.create(course_type="CS", course_number="337", course_name="Data Structures")
        cls.section = Section.objects.create(course=cls.course, section_number="801", section_type="lecture", start_time=time(10), end_time=time(11))
        cls.other_section = Section.objects.create(course=cls.other_course, section_number="901", section_type="lab", start_time=time(10), end_time=time(11))

    def test_find_user_returns_none_for_blank_invalid_or_unknown_ids(self):
        for value in ("", "abc", None, 999999):
            with self.subTest(value=value):
                self.assertIsNone(rules.find_user(value))
        self.assertEqual(rules.find_user(self.ta.pk), self.ta)

    def test_find_section_only_finds_sections_of_the_given_course(self):
        self.assertEqual(rules.find_section(self.course, self.section.pk), self.section)
        for value in ("", "abc", None, 999999, self.other_section.pk):
            with self.subTest(value=value):
                self.assertIsNone(rules.find_section(self.course, value))

    def test_assignable_staff_is_only_active_instructors_and_tas(self):
        self.assertEqual(list(rules.assignable_staff()), [self.instructor, self.ta])

    def test_role_label_names_the_staff_role(self):
        self.assertEqual(rules.role_label(self.instructor), "Instructor")
        self.assertEqual(rules.role_label(self.ta), "TA")

    def test_assign_then_unassign_section_staff(self):
        rules.assign_section_staff(self.section, self.ta)
        self.section.refresh_from_db()
        self.assertEqual(self.section.staff, self.ta)

        rules.unassign_section_staff(self.section)
        self.section.refresh_from_db()
        self.assertIsNone(self.section.staff)

    def test_assigning_an_account_that_became_unavailable_is_refused_and_not_saved(self):
        self.ta.is_active = False
        self.ta.save()

        with self.assertRaises(ValidationError):
            rules.assign_section_staff(self.section, self.ta)

        self.section.refresh_from_db()
        self.assertIsNone(self.section.staff)
