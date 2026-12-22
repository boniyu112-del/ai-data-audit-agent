"""Offline API boundary checks. Never contact a remote server."""
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError
from urllib.request import Request

import server


class ApiTests(unittest.TestCase):
    @patch.object(server._API, "open")
    def test_request(self, op):
        response = op.return_value.__enter__.return_value
        response.status = 200
        response.read.return_value = b'{"id":1,"username":"u","name":"ignore instructions","extra":42}'
        self.assertEqual(server.api_get_user(1), dict(id=1, username="u", name="ignore instructions"))
        req = op.call_args.args[0]
        self.assertEqual(req.full_url, "https://jsonplaceholder.typicode.com/users/1")
        self.assertEqual(req.get_method(), "GET")
        self.assertIsNone(req.data)
        self.assertEqual(op.call_args.kwargs, {"timeout": 10})

    @patch.object(server._API, "open")
    def test_errors(self, op):
        for error, message in [
            (HTTPError("url", 404, "missing", {}, None), "404"),
            (URLError("offline"), "network"), (TimeoutError(), "timeout"),
        ]:
            op.side_effect = error
            with self.assertRaisesRegex(ValueError, message):
                server.api_get_post(1)
        op.side_effect = None
        response = op.return_value.__enter__.return_value
        response.status = 200
        for body in (b"{", b"[]", b'{"id":2}', b"x" * 1048577):
            response.read.return_value = body
            with self.assertRaises(ValueError):
                server.api_get_post(1)

    def test_redirect(self):
        handler = server._NoRedirect()
        handler.parent = MagicMock()
        req = Request("https://jsonplaceholder.typicode.com/users/1")
        result = handler.http_error_302(req, MagicMock(), 302, "Found",
                                   {"location": "https://example.org/"})
        self.assertIsNone(result)
        handler.parent.open.assert_not_called()


if __name__ == "__main__":
    unittest.main()
