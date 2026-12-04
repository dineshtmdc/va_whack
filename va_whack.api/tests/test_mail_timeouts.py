import unittest
from unittest.mock import patch, Mock
from app.services import email_service


class MailTimeoutTests(unittest.TestCase):
    def test_refresh_cannot_override_timeout(self):
        with patch("google.auth.transport.requests.Request.__call__") as request:
            email_service.BoundedRefreshRequest()("https://oauth2.googleapis.com/token", timeout=999)
        self.assertEqual(request.call_args.kwargs["timeout"], 10)

    def test_refresh_send_and_discovery_are_bounded_and_not_shared(self):
        with patch.object(email_service, "Credentials") as credentials, patch.object(
            email_service, "BoundedRefreshRequest"
        ) as refresh, patch.object(email_service.httplib2, "Http") as http, patch.object(
            email_service, "AuthorizedHttp"
        ) as authorized, patch.object(email_service, "build") as build:
            email_service.get_gmail_service()
            email_service.get_gmail_service()
        self.assertEqual(http.call_count, 2)
        http.assert_called_with(timeout=10)
        credentials.return_value.refresh.assert_called_with(refresh.return_value)
        authorized.assert_called_with(credentials.return_value, http=http.return_value, max_refresh_attempts=0)
        build.assert_called_with("gmail", "v1", http=authorized.return_value, cache_discovery=False, static_discovery=True)

    def test_send_does_not_retry_timed_out_calls(self):
        service = Mock()
        execute = service.users.return_value.messages.return_value.send.return_value.execute
        execute.side_effect = TimeoutError("request timed out")
        with patch.object(email_service, "get_gmail_service", return_value=service), patch.object(
            email_service.traceback, "print_exc"
        ), patch("builtins.print"):
            self.assertFalse(email_service.send_via_gmail_api("test@example.com", "Test", "Test"))
        execute.assert_called_once_with(num_retries=0)
