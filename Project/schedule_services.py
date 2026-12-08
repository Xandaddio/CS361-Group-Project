"""Rules for PB-07 (assign staff to courses) and PB-08 (view schedules).

These helpers hold the logic so the views stay thin and the rules can be
unit-tested without any HTTP requests.
"""

from django.contrib.auth import get_user_model

from .models import Enrollment, StaffAssignment
from .roles import INSTRUCTOR, STAFF_ACCOUNT_ROLES, can_fill_staff_role, is_administrator

STAFF_ROLES = tuple(STAFF_ACCOUNT_ROLES)


def display_name(user):
    """Return the person's full name, or their username when no name is set."""
    return user.get_full_name() or user.get_username()


def find_user(raw_id):
    """Return the user with this id, or None when the id is blank, invalid or unknown."""
    try:
        return get_user_model().objects.get(pk=raw_id)
    except (ValueError, TypeError, get_user_model().DoesNotExist):
        return None


def staff_accounts():
    """All Instructor and TA accounts, whether or not they are active."""
    return get_user_model().objects.filter(role__in=STAFF_ACCOUNT_ROLES.values())


def assignable_staff(course):
    """Active Instructor/TA accounts that are not yet assigned to this course."""
    return (
        staff_accounts()
        .filter(is_active=True)
        .exclude(course_staff_assignments__course=course)
        .order_by("first_name", "last_name", "pk")
    )


def assignment_errors(course, user, role):
    """Return the reasons this assignment is not allowed (an empty list means it is)."""
    if role not in STAFF_ACCOUNT_ROLES:
        return ["Select a valid role."]
    if user is None:
        return ["Select a valid staff account."]
    if course.staff_assignments.filter(user=user).exists():
        return [f"{display_name(user)} is already assigned to this course."]
    if role == INSTRUCTOR and course.staff_assignments.filter(role=INSTRUCTOR).exists():
        return ["This course already has an instructor."]
    if not can_fill_staff_role(user, role):
        return [f"Select an active {role} account."]
    return []


def schedule_viewer(user, course):
    """Return how this user may see the course schedule: admin, staff, student or None."""
    if is_administrator(user):
        return "admin"
    if StaffAssignment.objects.filter(course=course, user=user).exists():
        return "staff"
    if Enrollment.objects.filter(course=course, student=user).exists():
        return "student"
    return None


def limit_to_dates(queryset, from_date=None, to_date=None):
    """Keep only rows dated within the (inclusive) range; either end may be omitted."""
    if from_date:
        queryset = queryset.filter(date__gte=from_date)
    if to_date:
        queryset = queryset.filter(date__lte=to_date)
    return queryset
