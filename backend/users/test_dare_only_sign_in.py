from importlib import import_module

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase

clear_passwords = import_module('users.migrations.0005_clear_local_passwords').clear_passwords

User = get_user_model()


class DareOnlySignInTests(TestCase):
    """People sign in through DARE; only the Django admin has a login of its own."""

    def setUp(self):
        self.student = User.objects.create_user(email='ranger@example.com', name='Ranger', password='old')
        self.staff = User.objects.create_user(
            email='staff@example.com', name='Staff', password='admin', is_staff=True
        )

    def test_there_is_no_second_login_page(self):
        for path in ('/api-auth/login/', '/api/users/register/'):
            self.assertEqual(self.client.get(path).status_code, 404)

    def test_a_django_session_does_not_open_the_api(self):
        self.client.force_login(self.staff)

        self.assertEqual(self.client.get('/api/users/me/').status_code, 401)

    def test_stored_passwords_are_cleared_except_for_the_admin(self):
        clear_passwords(apps, None)

        self.student.refresh_from_db()
        self.staff.refresh_from_db()
        self.assertFalse(self.student.has_usable_password())
        self.assertTrue(self.staff.check_password('admin'))
