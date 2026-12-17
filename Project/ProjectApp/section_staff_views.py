from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from . import section_staff_services as rules
from .models import Course
from .views import AdministratorRequiredMixin


class SectionStaffView(AdministratorRequiredMixin, View):
    """PB-07: administrators assign (or unassign) an Instructor/TA on each section of a course."""

    template_name = "courses/section_staff.html"

    def get(self, request, pk):
        return self.render_page(request, get_object_or_404(Course, pk=pk))

    def post(self, request, pk):
        course = get_object_or_404(Course, pk=pk)
        action = request.POST.get("action")
        section = rules.find_section(course, request.POST.get("section"))
        if action == "assign":
            return self.assign(request, course, section)
        if action == "unassign":
            return self.unassign(request, course, section)
        return self.render_page(request, course, ["Choose a valid action."])

    def render_page(self, request, course, errors=()):
        context = {
            "course": course,
            "sections": course.sections.select_related("staff"),
            "staff_choices": [
                (user.pk, f"{rules.display_name(user)} ({rules.role_label(user)})")
                for user in rules.assignable_staff()
            ],
            "errors": list(errors),
        }
        return render(request, self.template_name, context)

    def assign(self, request, course, section):
        user = rules.find_user(request.POST.get("user"))
        errors = rules.section_assignment_errors(course, section, user)
        if errors:
            return self.render_page(request, course, errors)
        try:
            rules.assign_section_staff(section, user)
        except ValidationError as error:
            return self.render_page(request, course, error.messages)
        except (IntegrityError, get_user_model().DoesNotExist):
            return self.render_page(request, course, ["The assignment could not be saved."])
        messages.success(request, f"{rules.display_name(user)} was assigned to section {section.section_number}.")
        return redirect("courses:section_staff", pk=course.pk)

    def unassign(self, request, course, section):
        if section is None:
            return self.render_page(request, course, ["Select a valid section."])
        if section.staff_id is None:
            return self.render_page(request, course, [f"Section {section.section_number} has no staff assigned."])
        rules.unassign_section_staff(section)
        messages.success(request, f"Staff were removed from section {section.section_number}.")
        return redirect("courses:section_staff", pk=course.pk)
