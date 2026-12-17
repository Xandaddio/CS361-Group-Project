"""Rules for PB-07: an administrator assigns an Instructor or TA to a course section."""

from django.contrib.auth import get_user_model
from django.db import transaction

from .roles import INSTRUCTOR, STAFF_ACCOUNT_ROLES, TA, is_active_staff


def display_name(user):
    """Full name when the account has one, otherwise the username."""
    return user.get_full_name() or user.get_username()


def role_label(user):
    """'Instructor' for lecturer accounts, 'TA' for TA accounts."""
    return INSTRUCTOR if user.role == STAFF_ACCOUNT_ROLES[INSTRUCTOR] else TA


def find_user(raw_id):
    """The user with this id, or None when it is blank, not a number, or unknown."""
    try:
        return get_user_model().objects.get(pk=raw_id)
    except (ValueError, TypeError, get_user_model().DoesNotExist):
        return None


def find_section(course, raw_id):
    """The section of *this* course with this id, or None."""
    try:
        return course.sections.get(pk=raw_id)
    except (ValueError, TypeError, course.sections.model.DoesNotExist):
        return None


def assignable_staff():
    """Active Instructor and TA accounts: the only people a section may be given to."""
    return (
        get_user_model()
        .objects.filter(role__in=STAFF_ACCOUNT_ROLES.values(), is_active=True)
        .order_by("first_name", "last_name", "pk")
    )


def section_assignment_errors(course, section, user):
    """Reasons this assignment is not allowed (an empty list means it is allowed)."""
    if section is None or section.course_id != course.pk:
        return ["Select a valid section."]
    if user is None:
        return ["Select a valid staff account."]
    if not is_active_staff(user):
        return ["Select an active Instructor or TA account."]
    if section.staff_id == user.pk:
        return [f"{display_name(user)} is already assigned to section {section.section_number}."]
    return []


@transaction.atomic
def assign_section_staff(section, user):
    """Give the section to this staff member, rechecking the account is still available."""
    current = get_user_model().objects.select_for_update().get(pk=user.pk)
    section.staff = current
    section.full_clean()
    section.save(update_fields=["staff"])
    return section


@transaction.atomic
def unassign_section_staff(section):
    """Leave the section with no staff member."""
    section.staff = None
    section.save(update_fields=["staff"])
    return section
