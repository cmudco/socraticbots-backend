"""Tests for the settings a deployment must bring."""

import os
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase


class SecretKeyTests(SimpleTestCase):
    def start(self, key: str, debug: str = "False") -> subprocess.CompletedProcess:
        env = {**os.environ, "DJANGO_SECRET_KEY": key, "SECRET_KEY": "", "DEBUG": debug}
        return subprocess.run(
            [sys.executable, "-c", "import core.settings"],
            cwd=settings.BASE_DIR, env=env, capture_output=True, text=True,
        )

    def test_a_deployment_needs_a_key_of_its_own(self) -> None:
        for key in ("", "change-me"):
            with self.subTest(key=key):
                started = self.start(key)
                self.assertNotEqual(started.returncode, 0)
                self.assertIn("Set DJANGO_SECRET_KEY", started.stderr)
        self.assertEqual(self.start("random-and-private").returncode, 0)
        self.assertEqual(self.start("", debug="True").returncode, 0)
