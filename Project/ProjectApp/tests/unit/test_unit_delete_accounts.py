
from django.contrib.auth import get_user_model, authenticate
from django.test import Client, TestCase
from django.urls import reverse

User = get_user_model()

PASSWORD = "StrongTestPassword123!"


class DeleteAccountBaseTest(TestCase):
    def setUp(self):
        # Create an administrator.
        self.admin = User.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password=PASSWORD
        )

        # Create an account that will be deactivated.
        self.target_user = User.objects.create_user(
            username="student",
            email="student@example.com",
            password=PASSWORD,
            role=User.Role.STUDENT
        )

        # Log in as administrator.
        self.client.force_login(self.admin)

        # Assumes the URL is named delete_account
        # and accepts the account's primary key.
        self.url = reverse(
            "delete_account",
            args=[self.target_user.pk]
        )


class SuccessfulAccountDeletionTests(DeleteAccountBaseTest):

    def test_admin_can_open_delete_confirmation_page(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "staff/delete_account_confirm.html")
        self.assertEqual(response.context["target_user"], self.target_user)
        self.assertContains(response, self.target_user.email)
        self.assertContains(response, self.target_user.get_role_display())
        self.assertContains(response, 'name="csrfmiddlewaretoken"')

    def test_admin_can_deactivate_account(self):
        response = self.client.post(
            self.url,
            {"confirm_delete": "yes"}
        )

        self.target_user.refresh_from_db()

        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.target_user.is_active)
        self.assertFalse(self.target_user.has_usable_password())
        self.assertRedirects(
            response,
            reverse("admin_dashboard"),
            fetch_redirect_response=False,
        )
        self.assertIn(
            "Account for student@example.com has been deactivated.",
            [str(message) for message in response.wsgi_request._messages],
        )

    def test_deactivated_account_remains_in_database(self):
        self.client.post(
            self.url,
            {"confirm_delete": "yes"}
        )

        self.assertTrue(
            User.objects.filter(pk=self.target_user.pk).exists()
        )

    def test_deactivated_account_cannot_log_in(self):
        self.client.post(
            self.url,
            {"confirm_delete": "yes"}
        )

        self.target_user.refresh_from_db()

        self.assertFalse(self.target_user.is_active)

        authenticated_user = authenticate(
            username="student",
            password=PASSWORD
        )

        self.assertIsNone(authenticated_user)


class CancelAccountDeletionTests(DeleteAccountBaseTest):

    def test_canceling_deletion_keeps_account_active(self):
        response = self.client.post(
            self.url,
            {"confirm_delete": "no"}
        )

        self.target_user.refresh_from_db()

        self.assertTrue(self.target_user.is_active)
        self.assertTrue(self.target_user.has_usable_password())


class ProtectedAccountDeletionTests(DeleteAccountBaseTest):

    def test_superuser_account_cannot_be_deactivated(self):
        other_superuser = User.objects.create_superuser(
            username="other_admin",
            email="other_admin@example.com",
            password=PASSWORD,
        )
        url = reverse("delete_account", args=[other_superuser.pk])

        response = self.client.post(url, {"confirm_delete": "yes"})

        other_superuser.refresh_from_db()

        self.assertEqual(response.status_code, 302)
        self.assertRedirects(
            response,
            reverse("admin_dashboard"),
            fetch_redirect_response=False,
        )
        self.assertTrue(other_superuser.is_active)
        self.assertTrue(other_superuser.has_usable_password())
        self.assertIn(
            "Superuser accounts cannot be deactivated.",
            [str(message) for message in response.wsgi_request._messages],
        )

    def test_confirmation_page_is_not_shown_for_superuser_account(self):
        other_superuser = User.objects.create_superuser(
            username="other_admin",
            email="other_admin@example.com",
            password=PASSWORD,
        )
        url = reverse("delete_account", args=[other_superuser.pk])

        response = self.client.get(url)

        self.assertEqual(response.status_code, 302)
        self.assertTemplateNotUsed(response, "staff/delete_account_confirm.html")

    def test_admin_cannot_deactivate_own_account(self):
        url = reverse("delete_account", args=[self.admin.pk])

        response = self.client.post(url, {"confirm_delete": "yes"})

        self.admin.refresh_from_db()

        self.assertEqual(response.status_code, 302)
        self.assertRedirects(
            response,
            reverse("admin_dashboard"),
            fetch_redirect_response=False,
        )
        self.assertTrue(self.admin.is_active)
        self.assertTrue(self.admin.has_usable_password())
        self.assertIn(
            "You cannot deactivate your own account.",
            [str(message) for message in response.wsgi_request._messages],
        )


class UnauthorizedAccountDeletionTests(DeleteAccountBaseTest):

    def test_anonymous_user_cannot_delete_account(self):
        self.client.logout()

        response = self.client.post(
            self.url,
            {"confirm_delete": "yes"}
        )

        self.target_user.refresh_from_db()

        self.assertIn(response.status_code, [302, 403])
        self.assertTrue(self.target_user.is_active)

    def test_non_admin_cannot_delete_account(self):
        student = User.objects.create_user(
            username="another_student",
            email="another@example.com",
            password=PASSWORD,
            role=User.Role.STUDENT
        )

        self.client.force_login(student)

        response = self.client.post(
            self.url,
            {"confirm_delete": "yes"}
        )

        self.target_user.refresh_from_db()

        self.assertIn(response.status_code, [302, 403])
        self.assertTrue(self.target_user.is_active)

    def test_staff_member_without_admin_privileges_cannot_delete(self):
        staff_user = User.objects.create_user(
            username="staff",
            email="staff@example.com",
            password=PASSWORD,
            is_staff=True
        )

        self.client.force_login(staff_user)

        response = self.client.post(
            self.url,
            {"confirm_delete": "yes"}
        )

        self.target_user.refresh_from_db()

        self.assertIn(response.status_code, [302, 403])
        self.assertTrue(self.target_user.is_active)


class InvalidAccountDeletionTests(DeleteAccountBaseTest):

    def test_confirm_post_requires_a_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)

        response = client.post(self.url, {"confirm_delete": "yes"})

        self.target_user.refresh_from_db()
        self.assertEqual(response.status_code, 403)
        self.assertTrue(self.target_user.is_active)

    def test_get_request_does_not_delete_account(self):
        self.client.get(self.url)

        self.target_user.refresh_from_db()

        self.assertTrue(self.target_user.is_active)

    def test_unconfirmed_post_does_not_delete_account(self):
        response = self.client.post(self.url, {})

        self.target_user.refresh_from_db()

        self.assertTrue(self.target_user.is_active)
        self.assertTrue(self.target_user.has_usable_password())
        self.assertIn(
            "Deletion was not confirmed. The account was not changed.",
            [str(message) for message in response.wsgi_request._messages],
        )

    def test_nonexistent_account_returns_404(self):
        url = reverse(
            "delete_account",
            args=[999999]
        )

        response = self.client.post(
            url,
            {"confirm_delete": "yes"}
        )

        self.assertEqual(response.status_code, 404)
