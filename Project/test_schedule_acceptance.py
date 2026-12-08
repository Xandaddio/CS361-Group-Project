"""Acceptance scenarios for PB-08: viewing office-hour schedules by course or by staff member."""

from datetime import time, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ...models import Availability, Course, Enrollment, OfficeHour, StaffAssignment


class ScheduleTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        def make(name, role):
            email = f"{name.lower()}@example.test"
            return User.objects.create_user(username=email, email=email, first_name=name, role=role)

        cls.admin = make("Boss", User.Role.ADMIN)
        cls.instructor = make("Ada", User.Role.LECTURER)
        cls.ta = make("Grace", User.Role.TA)
        cls.other_ta = make("Linus", User.Role.TA)
        cls.student = make("Charles", User.Role.STUDENT)
        cls.course = Course.objects.create(course_number="CS361", course_name="Software Engineering")
        cls.other_course = Course.objects.create(course_number="CS337", course_name="Data Structures")

    def setUp(self):
        self.client.force_login(self.admin)

    def course_url(self, course=None):
        return reverse("courses:schedule", args=[(course or self.course).pk])

    def staff_url(self, user):
        return reverse("courses:staff_schedule", args=[user.pk])

    def assign(self, user, course, role):
        return StaffAssignment.objects.create(course=course, user=user, role=role)

    def day(self, days_from_today):
        return timezone.localdate() + timedelta(days=days_from_today)

    def availability(self, assignment, location, days=2, start=time(9), end=time(10)):
        return Availability.objects.create(assignment=assignment, date=self.day(days), start_time=start, end_time=end, location=location)

    def office_hour(self, assignment, location, days=2, start=time(14), end=time(15), status="scheduled"):
        return OfficeHour.objects.create(assignment=assignment, date=self.day(days), start_time=start, end_time=end, location=location, status=status)

    def assert_error_text(self, response):
        text = response.content.decode(errors="replace").lower()
        self.assertTrue(any(term in text for term in ("invalid", "valid", "error")))

    def assert_redirects_to_login(self, url):
        self.client.logout()
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}", fetch_redirect_response=False)


class CourseScheduleTests(ScheduleTestCase):
    def test_administrator_sees_course_staff_availability_and_office_hours(self):
        instructor = self.assign(self.instructor, self.course, "Instructor")
        ta = self.assign(self.ta, self.course, "TA")
        self.availability(instructor, "Avail Room 1")
        self.office_hour(ta, "Office Room 1")

        response = self.client.get(self.course_url())

        self.assertEqual(response.status_code, 200)
        for text in ("CS361", "Ada", "Grace", "Avail Room 1", "Office Room 1"):
            self.assertContains(response, text)

    def test_schedule_only_shows_data_from_the_selected_course(self):
        mine = self.assign(self.ta, self.course, "TA")
        theirs = self.assign(self.other_ta, self.other_course, "TA")
        self.office_hour(mine, "Mine Room")
        self.office_hour(theirs, "Theirs Room")

        response = self.client.get(self.course_url())

        self.assertContains(response, "Mine Room")
        self.assertNotContains(response, "Theirs Room")
        self.assertNotContains(response, "Linus")

    def test_administrator_can_open_every_course_schedule(self):
        for course in (self.course, self.other_course):
            with self.subTest(course=course.course_number):
                self.assertEqual(self.client.get(self.course_url(course)).status_code, 200)

    def test_assigned_staff_and_enrolled_student_can_view_their_course(self):
        self.assign(self.instructor, self.course, "Instructor")
        self.assign(self.ta, self.course, "TA")
        Enrollment.objects.create(course=self.course, student=self.student)
        for label, user in (("instructor", self.instructor), ("ta", self.ta), ("student", self.student)):
            with self.subTest(role=label):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.course_url()).status_code, 200)

    def test_users_unrelated_to_the_course_cannot_view_its_schedule(self):
        self.assign(self.instructor, self.other_course, "Instructor")
        Enrollment.objects.create(course=self.other_course, student=self.student)
        for label, user in (("instructor", self.instructor), ("ta", self.ta), ("student", self.student)):
            with self.subTest(role=label):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.course_url()).status_code, 403)

    def test_student_sees_scheduled_office_hours_but_not_availability_or_canceled_hours(self):
        ta = self.assign(self.ta, self.course, "TA")
        self.availability(ta, "Private Avail Room")
        self.office_hour(ta, "Public Office Room")
        self.office_hour(ta, "Canceled Office Room", days=3, status="canceled")
        Enrollment.objects.create(course=self.course, student=self.student)
        self.client.force_login(self.student)

        response = self.client.get(self.course_url())

        self.assertContains(response, "Public Office Room")
        self.assertNotContains(response, "Private Avail Room")
        self.assertNotContains(response, "Canceled Office Room")

    def test_staff_and_administrators_see_the_status_of_canceled_office_hours(self):
        ta = self.assign(self.ta, self.course, "TA")
        self.office_hour(ta, "Canceled Office Room", status="canceled")

        response = self.client.get(self.course_url())

        self.assertContains(response, "Canceled Office Room")
        self.assertContains(response, "Canceled")

    def test_course_without_staff_or_hours_shows_empty_state(self):
        text = self.client.get(self.course_url()).content.decode(errors="replace").lower()

        self.assertTrue(any(term in text for term in ("no staff", "no office hours", "nothing scheduled")))

    def test_staff_filter_limits_office_hours_to_one_staff_member(self):
        ta = self.assign(self.ta, self.course, "TA")
        other = self.assign(self.other_ta, self.course, "TA")
        self.office_hour(ta, "Grace Room")
        self.office_hour(other, "Linus Room")

        response = self.client.get(self.course_url(), {"staff": self.ta.pk})

        self.assertContains(response, "Grace Room")
        self.assertNotContains(response, "Linus Room")

    def test_date_filter_limits_displayed_office_hours(self):
        ta = self.assign(self.ta, self.course, "TA")
        self.office_hour(ta, "Soon Room", days=2)
        self.office_hour(ta, "Later Room", days=20)

        response = self.client.get(self.course_url(), {"from_date": self.day(0).isoformat(), "to_date": self.day(7).isoformat()})

        self.assertContains(response, "Soon Room")
        self.assertNotContains(response, "Later Room")

    def test_invalid_filters_stay_on_page_and_report_errors(self):
        self.assign(self.ta, self.course, "TA")
        cases = [
            {"from_date": self.day(10).isoformat(), "to_date": self.day(1).isoformat()},
            {"from_date": "not-a-date"},
            {"staff": "abc"},
            {"staff": self.other_ta.pk},
        ]
        for params in cases:
            with self.subTest(params=params):
                response = self.client.get(self.course_url(), params)
                self.assertEqual(response.status_code, 200)
                self.assert_error_text(response)

    def test_administrator_sees_assign_staff_link_but_students_do_not(self):
        Enrollment.objects.create(course=self.course, student=self.student)
        assign_url = reverse("courses:assignments", args=[self.course.pk])

        self.assertContains(self.client.get(self.course_url()), assign_url)
        self.client.force_login(self.student)
        self.assertNotContains(self.client.get(self.course_url()), assign_url)

    def test_missing_course_returns_not_found(self):
        self.assertEqual(self.client.get(reverse("courses:schedule", args=[999999])).status_code, 404)

    def test_anonymous_user_is_redirected_to_login(self):
        self.assert_redirects_to_login(self.course_url())


class StaffScheduleTests(ScheduleTestCase):
    def test_administrator_sees_staff_member_across_all_courses(self):
        first = self.assign(self.ta, self.course, "TA")
        second = self.assign(self.ta, self.other_course, "TA")
        self.office_hour(first, "CS361 Room")
        self.office_hour(second, "CS337 Room")

        response = self.client.get(self.staff_url(self.ta))

        self.assertEqual(response.status_code, 200)
        for text in ("Grace", "CS361", "CS337", "CS361 Room", "CS337 Room"):
            self.assertContains(response, text)

    def test_availability_and_office_hours_are_both_listed(self):
        assignment = self.assign(self.ta, self.course, "TA")
        self.availability(assignment, "Avail Room")
        self.office_hour(assignment, "Office Room")

        response = self.client.get(self.staff_url(self.ta))

        self.assertContains(response, "Avail Room")
        self.assertContains(response, "Office Room")

    def test_canceled_office_hours_are_listed_with_their_status(self):
        assignment = self.assign(self.ta, self.course, "TA")
        self.office_hour(assignment, "Canceled Room", status="canceled")

        response = self.client.get(self.staff_url(self.ta))

        self.assertContains(response, "Canceled Room")
        self.assertContains(response, "Canceled")

    def test_only_the_selected_staff_members_data_is_shown(self):
        mine = self.assign(self.ta, self.course, "TA")
        theirs = self.assign(self.other_ta, self.course, "TA")
        self.office_hour(mine, "Grace Room")
        self.office_hour(theirs, "Linus Room")

        response = self.client.get(self.staff_url(self.ta))

        self.assertContains(response, "Grace Room")
        self.assertNotContains(response, "Linus Room")

    def test_entries_are_sorted_by_date_then_start_time(self):
        assignment = self.assign(self.ta, self.course, "TA")
        self.office_hour(assignment, "Third Room", days=5)
        self.office_hour(assignment, "Second Room", days=2, start=time(15), end=time(16))
        self.office_hour(assignment, "First Room", days=2, start=time(9), end=time(10))

        response = self.client.get(self.staff_url(self.ta))

        self.assertEqual(response.status_code, 200)
        text = response.content.decode(errors="replace")
        positions = [text.index(room) for room in ("First", "Second", "Third")]
        self.assertEqual(positions, sorted(positions))

    def test_staff_member_without_assignments_shows_empty_state(self):
        response = self.client.get(self.staff_url(self.other_ta))

        self.assertEqual(response.status_code, 200)
        text = response.content.decode(errors="replace").lower()
        self.assertTrue(any(term in text for term in ("no courses", "no office hours", "nothing scheduled")))

    def test_date_range_filter_limits_displayed_entries(self):
        assignment = self.assign(self.ta, self.course, "TA")
        self.office_hour(assignment, "Soon Room", days=2)
        self.office_hour(assignment, "Later Room", days=20)

        response = self.client.get(self.staff_url(self.ta), {"from_date": self.day(0).isoformat(), "to_date": self.day(7).isoformat()})

        self.assertContains(response, "Soon Room")
        self.assertNotContains(response, "Later Room")

    def test_invalid_date_range_stays_on_page_and_reports_errors(self):
        cases = [
            {"from_date": self.day(10).isoformat(), "to_date": self.day(1).isoformat()},
            {"from_date": "not-a-date", "to_date": self.day(1).isoformat()},
        ]
        for params in cases:
            with self.subTest(params=params):
                response = self.client.get(self.staff_url(self.ta), params)
                self.assertEqual(response.status_code, 200)
                self.assert_error_text(response)

    def test_unknown_or_non_staff_account_returns_not_found(self):
        for label, user_id in (("unknown", 999999), ("student", self.student.pk), ("administrator", self.admin.pk)):
            with self.subTest(target=label):
                self.assertEqual(self.client.get(reverse("courses:staff_schedule", args=[user_id])).status_code, 404)

    def test_only_administrators_can_view_a_staff_schedule(self):
        for label, user in (("instructor", self.instructor), ("ta viewing own schedule", self.ta), ("student", self.student)):
            with self.subTest(user=label):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.staff_url(self.ta)).status_code, 403)

    def test_anonymous_user_is_redirected_to_login(self):
        self.assert_redirects_to_login(self.staff_url(self.ta))
