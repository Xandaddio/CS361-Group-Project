"""PB-07 acceptance scenarios: administrators assign Instructors and TAs to course sections."""

from datetime import time

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from ...models import Course, Section


class SectionStaffAssignmentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        def make(name, role, **extra):
            email = f"{name.lower()}@example.test"
            return User.objects.create_user(username=email, email=email, first_name=name, role=role, **extra)

        cls.admin = make("Boss", User.Role.ADMIN)
        cls.instructor = make("Ada", User.Role.LECTURER)
        cls.ta = make("Grace", User.Role.TA)
        cls.other_ta = make("Linus", User.Role.TA)
        cls.student = make("Charles", User.Role.STUDENT)
        cls.inactive_ta = make("Ivan", User.Role.TA, is_active=False)
        cls.course = Course.objects.create(course_type="CS", course_number="361", course_name="Software Engineering")
        cls.other_course = Course.objects.create(course_type="CS", course_number="337", course_name="Data Structures")
        cls.lecture = cls.section(cls.course, "801", "lecture", cls.instructor)
        cls.lab = cls.section(cls.course, "802", "lab", None)
        cls.other_section = cls.section(cls.other_course, "901", "lecture", cls.other_ta)

    @staticmethod
    def section(course, number, kind, staff):
        return Section.objects.create(course=course, section_number=number, section_type=kind, start_time=time(10), end_time=time(11), staff=staff)

    def setUp(self):
        self.client.force_login(self.admin)

    def url(self, course=None):
        return reverse("courses:section_staff", args=[(course or self.course).pk])

    def assign(self, section, user, course=None):
        return self.client.post(self.url(course), {"action": "assign", "section": section.pk, "user": user.pk}, follow=True)

    def unassign(self, section, course=None):
        return self.client.post(self.url(course), {"action": "unassign", "section": section.pk}, follow=True)

    def record_snapshot(self):
        User = get_user_model()
        snapshot = {model.__name__: list(model.objects.order_by("pk").values()) for model in (Course, Section, User)}
        for row in snapshot["User"]:
            row.pop("last_login", None)
        return snapshot

    def assert_rejected(self, payload, course=None):
        before = self.record_snapshot()
        response = self.client.post(self.url(course), payload, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(before, self.record_snapshot())
        return response

    def test_page_lists_this_courses_sections_with_their_current_staff(self):
        response = self.client.get(self.url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "801")
        self.assertContains(response, "802")
        self.assertContains(response, "Ada")
        self.assertContains(response, "Unassigned")
        self.assertNotContains(response, "901")

    def test_staff_dropdown_offers_only_active_instructor_and_ta_accounts(self):
        response = self.client.get(self.url())

        self.assertContains(response, "Grace (TA)")
        self.assertContains(response, "Ada (Instructor)")
        self.assertNotContains(response, "Charles")
        self.assertNotContains(response, "Ivan")

    def test_assign_a_ta_to_a_section_without_staff(self):
        response = self.assign(self.lab, self.ta)

        self.assertEqual(response.status_code, 200)
        self.lab.refresh_from_db()
        self.assertEqual(self.lab.staff, self.ta)

    def test_assign_an_instructor_to_a_section(self):
        self.assign(self.lab, self.instructor)

        self.lab.refresh_from_db()
        self.assertEqual(self.lab.staff, self.instructor)

    def test_assigning_a_different_person_replaces_the_current_staff(self):
        self.assign(self.lecture, self.ta)

        self.lecture.refresh_from_db()
        self.assertEqual(self.lecture.staff, self.ta)

    def test_same_staff_member_can_staff_several_sections(self):
        self.assign(self.lab, self.instructor)

        self.assertEqual(Section.objects.filter(staff=self.instructor).count(), 2)

    def test_new_assignment_is_displayed_on_the_course_detail_page(self):
        self.assign(self.lab, self.ta)

        self.assertContains(self.client.get(reverse("courses:detail", args=[self.course.pk])), "Grace")

    def test_assignment_is_shown_again_on_the_assignment_page_after_saving(self):
        response = self.assign(self.lab, self.ta)

        self.assertContains(response, "was assigned to section 802")
        self.assertContains(response, "Unassign")

    def test_unassign_clears_only_that_section(self):
        self.assign(self.lab, self.ta)

        response = self.unassign(self.lab)

        self.assertEqual(response.status_code, 200)
        self.lab.refresh_from_db()
        self.lecture.refresh_from_db()
        self.assertIsNone(self.lab.staff)
        self.assertEqual(self.lecture.staff, self.instructor)

    def test_assigning_the_current_staff_member_again_is_rejected(self):
        self.assert_rejected({"action": "assign", "section": self.lecture.pk, "user": self.instructor.pk})

    def test_ineligible_or_unknown_staff_accounts_are_rejected(self):
        cases = [
            ("student", self.student.pk),
            ("administrator", self.admin.pk),
            ("inactive ta", self.inactive_ta.pk),
            ("unknown", 999999),
            ("not a number", "abc"),
            ("blank", ""),
        ]
        for label, user_id in cases:
            with self.subTest(account=label):
                self.assert_rejected({"action": "assign", "section": self.lab.pk, "user": user_id})

    def test_missing_unknown_or_foreign_section_is_rejected(self):
        for label, section_id in (("blank", ""), ("unknown", 999999), ("not a number", "abc"), ("other course", self.other_section.pk)):
            with self.subTest(section=label):
                self.assert_rejected({"action": "assign", "section": section_id, "user": self.ta.pk})

    def test_unassigning_unknown_foreign_or_already_empty_sections_is_rejected(self):
        for label, section_id in (("unknown", 999999), ("other course", self.other_section.pk), ("already empty", self.lab.pk)):
            with self.subTest(section=label):
                self.assert_rejected({"action": "unassign", "section": section_id})

    def test_unknown_or_missing_action_changes_nothing(self):
        before = self.record_snapshot()
        for action in ("", "delete", "ASSIGN", "update"):
            with self.subTest(action=action):
                self.client.post(self.url(), {"action": action, "section": self.lab.pk, "user": self.ta.pk}, follow=True)
                self.assertEqual(before, self.record_snapshot())

    def test_course_without_sections_shows_an_empty_message_and_add_section_link(self):
        empty = Course.objects.create(course_type="CS", course_number="999", course_name="Empty")

        response = self.client.get(self.url(empty))

        self.assertContains(response, "No sections have been added yet")
        self.assertContains(response, reverse("courses:add_section", args=[empty.pk]))

    def test_only_administrators_can_open_or_change_assignments(self):
        User = get_user_model()
        staff_flag = User.objects.create_user(username="stan@example.test", email="stan@example.test", role=User.Role.LECTURER, is_staff=True)
        before = self.record_snapshot()
        for label, user in (("instructor", self.instructor), ("ta", self.ta), ("student", self.student), ("is_staff instructor", staff_flag)):
            with self.subTest(user=label):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.url()).status_code, 403)
                assign = {"action": "assign", "section": self.lab.pk, "user": self.ta.pk}
                self.assertEqual(self.client.post(self.url(), assign).status_code, 403)
                self.assertEqual(self.client.post(self.url(), {"action": "unassign", "section": self.lecture.pk}).status_code, 403)
                self.assertEqual(before, self.record_snapshot())

    def test_a_superuser_can_also_assign_staff(self):
        User = get_user_model()
        root = User.objects.create_superuser(username="root@example.test", email="root@example.test", password="x" * 12)
        self.client.force_login(root)

        self.assign(self.lab, self.ta)

        self.lab.refresh_from_db()
        self.assertEqual(self.lab.staff, self.ta)

    def test_anonymous_requests_redirect_to_login_without_changes(self):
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

        response = csrf_client.post(self.url(), {"action": "assign", "section": self.lab.pk, "user": self.ta.pk})

        self.assertEqual(response.status_code, 403)
        self.assertEqual(before, self.record_snapshot())

    def test_page_for_a_missing_course_returns_not_found(self):
        self.assertEqual(self.client.get(reverse("courses:section_staff", args=[999999])).status_code, 404)
