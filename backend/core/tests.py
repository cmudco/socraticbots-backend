"""
Tests for the health and readiness endpoints and the error-report payload.
"""

from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from core.sentry import init_sentry
from utils.dare_api import DareApiError


class HealthEndpointTests(TestCase):
    def test_health_answers_without_auth(self) -> None:
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    @patch("core.views.health_client.check_health")
    def test_ready_when_database_and_dare_are_up(self, check_health) -> None:
        response = self.client.get("/api/ready/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["checks"], {"database": "ok", "dare": "ok"})

    @patch("core.views.health_client.check_health")
    def test_not_ready_when_dare_is_down(self, check_health) -> None:
        check_health.side_effect = DareApiError("DARE health check failed: ConnectionError")
        response = self.client.get("/api/ready/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["status"], "not_ready")


class SentryPayloadTests(SimpleTestCase):
    def test_reports_keep_the_endpoint_but_not_bodies_or_query_strings(self) -> None:
        with patch("core.sentry.sentry_sdk.init") as init:
            init_sentry(dsn="https://key@localhost/1")
        options = init.call_args.kwargs
        self.assertEqual(options["max_request_body_size"], "never")

        call = {"url": "http://dare/api/conversations/", "http.query": "anonymous_session_id=park"}
        options["event_scrubber"].scrub_event({"breadcrumbs": {"values": [{"data": call}]}})
        self.assertEqual(call["url"], "http://dare/api/conversations/")
        self.assertNotIn("park", str(call["http.query"].value))
