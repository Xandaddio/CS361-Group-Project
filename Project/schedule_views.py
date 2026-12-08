from django import forms
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views import View

from . import schedule_services as rules
from .models import Availability, Course, OfficeHour, StaffAssignment
from .views import AdministratorRequiredMixin


class DateRangeForm(forms.Form):
    from_date = forms.DateField(required=False)
    to_date = forms.DateField(required=False)

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("from_date"), cleaned.get("to_date")
        if start and end and start > end:
            raise ValidationError("Invalid date range: the end date must not be before the start date.")
        return cleaned


class CourseScheduleFilterForm(DateRangeForm):
    staff = forms.ModelChoiceField(queryset=None, required=False)

    def __init__(self, *args, course, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["staff"].queryset = rules.staff_accounts().filter(course_staff_assignments__course=course).distinct()


def read_filters(form):
    """Return the cleaned filters, or {} when no filter was sent or it is invalid."""
    return form.cleaned_data if form.is_bound and form.is_valid() else {}


class CourseAssignmentsView(AdministratorRequiredMixin, View):
    """PB-07: administrators add and remove Instructor / TA assignments on a course."""

    template_name = "courses/assignments.html"

    def get(self, request, pk):
        return self.render_page(request, get_object_or_404(Course, pk=pk))

    def post(self, request, pk):
        course = get_object_or_404(Course, pk=pk)
        action = request.POST.get("action")
        if action == "add":
            return self.add(request, course)
        if action == "remove":
            return self.remove(request, course)
        return self.render_page(request, course, ["Choose a valid action."])

    def render_page(self, request, course, errors=()):
        choices = []
        for user in rules.assignable_staff(course):
            role = "Instructor" if user.role == user.Role.LECTURER else "TA"
            choices.append((user.pk, f"{rules.display_name(user)} ({user.email}) — {role}"))
        context = {
            "course": course,
            "assignments": course.staff_assignments.select_related("user").order_by("role", "user__first_name", "user__last_name", "pk"),
            "choices": choices,
            "roles": rules.STAFF_ROLES,
            "errors": list(errors),
        }
        return render(request, self.template_name, context)

    def add(self, request, course):
        role = request.POST.get("role", "")
        user = rules.find_user(request.POST.get("user"))
        errors = rules.assignment_errors(course, user, role)
        if errors:
            return self.render_page(request, course, errors)

        assignment = StaffAssignment(course=course, user=user, role=role)
        try:
            with transaction.atomic():
                assignment.full_clean()
                assignment.save()
        except ValidationError as error:
            return self.render_page(request, course, error.messages)
        except IntegrityError:
            return self.render_page(request, course, ["The assignment could not be saved."])

        messages.success(request, f"{rules.display_name(user)} was assigned as {role}.")
        return redirect("courses:assignments", pk=course.pk)

    def remove(self, request, course):
        try:
            assignment = course.staff_assignments.select_related("user").get(pk=request.POST.get("assignment"))
        except (ValueError, TypeError, StaffAssignment.DoesNotExist):
            return self.render_page(request, course, ["Select a valid assignment to remove."])

        name = rules.display_name(assignment.user)
        assignment.delete()
        messages.success(request, f"{name} was removed from this course.")
        return redirect("courses:assignments", pk=course.pk)


class CourseScheduleView(LoginRequiredMixin, UserPassesTestMixin, View):
    """PB-08 (by course): administrators, assigned staff and enrolled students."""

    login_url = reverse_lazy("login")
    template_name = "courses/schedule.html"

    def test_func(self):
        self.course = get_object_or_404(Course, pk=self.kwargs["pk"])
        self.viewer = rules.schedule_viewer(self.request.user, self.course)
        return self.viewer is not None

    def get(self, request, pk):
        form = CourseScheduleFilterForm(request.GET or None, course=self.course)
        filters = read_filters(form)
        dates = (filters.get("from_date"), filters.get("to_date"))

        office_hours = OfficeHour.objects.filter(assignment__course=self.course)
        availability = Availability.objects.filter(assignment__course=self.course)
        if filters.get("staff"):
            office_hours = office_hours.filter(assignment__user=filters["staff"])
            availability = availability.filter(assignment__user=filters["staff"])
        if self.viewer == "student":
            office_hours = office_hours.filter(status=OfficeHour.Status.SCHEDULED)

        context = {
            "course": self.course,
            "form": form,
            "assignments": self.course.staff_assignments.select_related("user").order_by("role", "user__first_name", "user__last_name", "pk"),
            "office_hours": rules.limit_to_dates(office_hours, *dates).select_related("assignment__user"),
            "availability": None if self.viewer == "student" else rules.limit_to_dates(availability, *dates).select_related("assignment__user"),
            "can_assign": self.viewer == "admin",
        }
        return render(request, self.template_name, context)


class StaffScheduleView(AdministratorRequiredMixin, View):
    """PB-08 (by staff member): administrators only."""

    template_name = "courses/staff_schedule.html"

    def get(self, request, user_id):
        staff = get_object_or_404(rules.staff_accounts(), pk=user_id)
        form = DateRangeForm(request.GET or None)
        filters = read_filters(form)
        dates = (filters.get("from_date"), filters.get("to_date"))

        context = {
            "staff": staff,
            "form": form,
            "assignments": StaffAssignment.objects.filter(user=staff).select_related("course").order_by("course__course_number"),
            "office_hours": rules.limit_to_dates(OfficeHour.objects.filter(assignment__user=staff), *dates).select_related("assignment__course"),
            "availability": rules.limit_to_dates(Availability.objects.filter(assignment__user=staff), *dates).select_related("assignment__course"),
        }
        return render(request, self.template_name, context)
