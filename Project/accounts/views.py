from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.models import Group
from django.db import DatabaseError, transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from ProjectApp.services import MSG_NO_ENROLLMENTS, student_courses

from .forms import EditStaffAccountForm, EmailLoginForm, PreferredNameForm
from .services import (
    MSG_PASSWORD_CHANGED,
    MSG_PREFERRED_NAME_REMOVED,
    MSG_PREFERRED_NAME_SAVED,
    authenticate_user,
    end_user_session,
    finish_password_change,
    get_dashboard_url_name,
    set_preferred_name,
    user_has_role,
)

User = get_user_model()


def login_view(request):
    """Handle login rendering, validation, authentication, and role routing."""
    if request.method == "POST":
        form = EmailLoginForm(request.POST)
        if form.is_valid():
            auth_result = authenticate_user(
                request,
                form.cleaned_data["email"],
                form.cleaned_data["password"],
            )

            if auth_result["status"] == "service_error":
                messages.error(request, "Login failed due to a system error. Please try again.")
                return render(request, "accounts/login.html", {"form": form, "next": request.POST.get("next", "")})

            if auth_result["status"] != "success" or auth_result["user"] is None:
                messages.error(request, "Invalid email or password.")
                return render(request, "accounts/login.html", {"form": form, "next": request.POST.get("next", "")})

            user = auth_result["user"]
            try:
                dashboard_url = get_dashboard_url_name(user)
            except ValueError:
                messages.error(request, "Account role is invalid. Contact support.")
                return render(request, "accounts/login.html", {"form": form, "next": request.POST.get("next", "")})

            login(request, user)
            return redirect(dashboard_url)

        messages.error(request, "Please fix the errors below.")
        return render(request, "accounts/login.html", {"form": form, "next": request.POST.get("next", "")})

    form = EmailLoginForm()
    return render(request, "accounts/login.html", {"form": form, "next": request.GET.get("next", "")})


@require_POST
def logout_view(request):
    """End the authenticated session on POST or render a safe retry page."""
    if end_user_session(request):
        return redirect("login")

    return render(
        request,
        "accounts/logout_error.html",
        status=500,
        context={
            "error_message": "Logout could not be completed.",
            "session_status": "Your session may still be active until logout succeeds.",
            "retry_action": "Please try logging out again.",
        },
    )


def _role_dashboard_or_login(request, role: str):
    """Treat wrong-role and anonymous dashboard access as unauthenticated."""
    if not request.user.is_authenticated or not user_has_role(request.user, role):
        return redirect(f"/login/?next={request.path}")
    return None


@never_cache
def admin_dashboard(request):
    denied = _role_dashboard_or_login(request, "admin")
    if denied:
        return denied
    staff_accounts = User.objects.filter(
        is_staff=True, role__in=(User.Role.LECTURER, User.Role.TA)
    ).order_by("first_name", "email")
    return render(
        request,
        "accounts/dashboard_admin.html",
        {"role": "Admin", "staff_accounts": staff_accounts},
    )


@never_cache
def lecturer_dashboard(request):
    denied = _role_dashboard_or_login(request, "lecturer")
    if denied:
        return denied
    return render(request, "accounts/dashboard_lecturer.html", {"role": "Lecturer"})


@never_cache
def ta_dashboard(request):
    denied = _role_dashboard_or_login(request, "ta")
    if denied:
        return denied
    return render(request, "accounts/dashboard_ta.html", {"role": "TA"})


@never_cache
def student_dashboard(request):
    denied = _role_dashboard_or_login(request, "student")
    if denied:
        return denied
    return render(
        request,
        "accounts/dashboard_student.html",
        {
            "role": "Student",
            "enrollments": student_courses(request.user),
            "no_enrollments_message": MSG_NO_ENROLLMENTS,
        },
    )


@never_cache
@login_required(login_url="login")
def protected_view_example(request):
    """Protected sample endpoint used to verify login and no-cache behavior."""
    return render(request, "accounts/protected_page.html", {"user": request.user})


@login_required(login_url="login")
@require_http_methods(["GET", "POST"])
def delete_account(request, user_id):
    # Only administrators can delete accounts.
    if not request.user.is_superuser:
        return HttpResponseForbidden(
            "You do not have permission to delete accounts."
        )

    # Find the account or return a 404 error.
    target_user = get_object_or_404(
        get_user_model(),
        pk=user_id
    )

    # Never deactivate another superuser or the acting account itself.
    if target_user.is_superuser:
        messages.error(
            request,
            "Superuser accounts cannot be deactivated.",
        )
        return redirect("admin_dashboard")
    if target_user.pk == request.user.pk:
        messages.error(
            request,
            "You cannot deactivate your own account.",
        )
        return redirect("admin_dashboard")

    if request.method == "GET":
        return render(
            request,
            "staff/delete_account_confirm.html",
            {"target_user": target_user},
        )

    if request.POST.get("confirm_delete") == "yes":
        target_user.is_active = False
        target_user.set_unusable_password()
        target_user.save(update_fields=("is_active", "password"))
        display_name = target_user.get_full_name() or target_user.email
        messages.success(
            request,
            f"Account for {display_name} has been deactivated.",
        )
        return redirect("admin_dashboard")

    messages.error(
        request,
        "Deletion was not confirmed. The account was not changed.",
    )
    return redirect("admin_dashboard")


def home(request):
    """Public home page. Logged-in users get a link to their own dashboard."""
    dashboard_url_name = None
    if request.user.is_authenticated:
        try:
            dashboard_url_name = get_dashboard_url_name(request.user)
        except ValueError:
            dashboard_url_name = None
    return render(request, "accounts/home.html", {"dashboard_url_name": dashboard_url_name})


@never_cache
@login_required(login_url="login")
def my_account(request):
    """PB-23 P24: the user's own account. Only the preferred name can be changed here."""
    if request.method == "POST":
        form = PreferredNameForm(request.POST)  # one field, so any other posted values are ignored
        if form.is_valid():
            name = set_preferred_name(request.user, form.cleaned_data["preferred_name"])
            messages.success(request, MSG_PREFERRED_NAME_SAVED if name else MSG_PREFERRED_NAME_REMOVED)
            return redirect("my_account")
    else:
        form = PreferredNameForm(initial={"preferred_name": request.user.preferred_name})
    return render(request, "accounts/my_account.html", {"form": form})


@never_cache
@login_required(login_url="login")
def change_password(request):
    """PB-23 P25: change one's own password; the current password is required."""
    if request.method == "POST":
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            finish_password_change(request, form)
            messages.success(request, MSG_PASSWORD_CHANGED)
            return redirect("my_account")
    else:
        form = PasswordChangeForm(request.user)
    return render(request, "accounts/change_password.html", {"form": form})


@login_required(login_url="login")
def edit_staff_account(request, user_id):
    """Allow superusers to update an instructor or TA account."""
    if not request.user.is_superuser:
        return render(
            request,
            "403.html",
            {"permission_message": "You are not authorized to edit staff accounts."},
            status=403,
        )

    target_user = User.objects.filter(
        pk=user_id, role__in=(User.Role.LECTURER, User.Role.TA)
    ).first()
    if target_user is None:
        messages.error(request, "Account could not be found.")
        return redirect("admin_dashboard")

    initial = {
        "name": target_user.first_name,
        "email": target_user.email,
        "role": "instructor" if target_user.role == User.Role.LECTURER else target_user.role,
    }

    if request.method == "POST":
        form = EditStaffAccountForm(request.POST, target_user=target_user)
        if form.is_valid():
            role = form.cleaned_data["role"]
            group_name = "Instructor" if role == "instructor" else "TA"
            user_role = User.Role.LECTURER if role == "instructor" else User.Role.TA
            try:
                with transaction.atomic():
                    group, _ = Group.objects.get_or_create(name=group_name)
                    target_user.first_name = form.cleaned_data["name"]
                    target_user.email = form.cleaned_data["email"]
                    target_user.username = form.cleaned_data["email"]
                    target_user.role = user_role
                    target_user.save()
                    target_user.groups.remove(
                        *Group.objects.filter(name__in=("Instructor", "TA"))
                    )
                    target_user.groups.add(group)
                messages.success(request, "Account updated.")
                return redirect("edit_staff_account", user_id=target_user.pk)
            except DatabaseError:
                messages.error(
                    request, "Your edits were unsuccessful, please try again later."
                )
        else:
            missing_fields = [
                field
                for field in ("name", "email", "role")
                if any(error.code == "required" for error in form.errors.as_data().get(field, []))
            ]
            if missing_fields:
                messages.error(request, f"Missing field: {', '.join(missing_fields)}.")
            else:
                messages.error(request, "Please correct the errors below.")
    else:
        form = EditStaffAccountForm(initial=initial, target_user=target_user)

    return render(
        request,
        "accounts/staff/edit_staff_account.html",
        {"form": form, "target_user": target_user},
    )
