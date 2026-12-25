from django.contrib.auth.hashers import make_password
from django.db import migrations


def clear_passwords(apps, schema_editor):
    """People sign in through DARE. Staff keep theirs for the Django admin."""
    User = apps.get_model('users', 'CustomUser')
    User.objects.filter(is_staff=False).update(password=make_password(None))


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0004_remove_is_professor'),
    ]

    operations = [
        migrations.RunPython(clear_passwords, migrations.RunPython.noop),
    ]
