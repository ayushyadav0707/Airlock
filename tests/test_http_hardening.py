"""Cache and browser safety boundaries on disposable harmless-fixture stores."""

import asyncio
from unittest import TestCase

from airlock.api import Gateway
from tests import test_workflow as baseline


class HttpHardeningTests(TestCase):
    setUp = baseline.WorkflowTests.setUp
    client = baseline.WorkflowTests.client
    submit = baseline.WorkflowTests.submit

    def assert_safety(self, response):
        for name, expected in (
            ("cache-control", "no-store"),
            ("x-content-type-options", "nosniff"),
            ("referrer-policy", "no-referrer"),
        ):
            self.assertEqual(response.headers.get_list(name), [expected])

    def test_private_metadata_media_and_handled_errors_are_not_cacheable(self):
        client = self.client()
        sid = self.submit()
        author = {"Authorization": "Bearer " + baseline.AUTHOR}
        operator = {"Authorization": "Bearer " + baseline.OPERATOR}
        cases = (
            ("/health", {}, 200),
            (f"/v1/submissions/{sid}", author, 200),
            (f"/v1/submissions/{sid}/audit", operator, 200),
            (f"/v1/submissions/{sid}/media", author, 200),
            (f"/v1/published/{sid}/media", {}, 404),
            (f"/v1/submissions/{sid}", {}, 401),
            ("/v1/submissions/missing", author, 404),
            ("/v1/review/tasks", author, 404),
            ("/unknown", {}, 404),
        )
        for path, headers, status in cases:
            with self.subTest(path=path, status=status):
                response = client.get(path, headers=headers)
                self.assertEqual(response.status_code, status, response.text)
                self.assert_safety(response)

    def test_early_authentication_body_and_json_refusals_receive_safety_headers(self):
        client = self.client()
        operator = {"Authorization": "Bearer " + baseline.OPERATOR}
        cases = (
            ({}, b"unparsed", 401),
            ({**operator, "Content-Length": str(self.settings.max_request_bytes + 1)}, b"", 413),
            ({**operator, "Content-Length": "invalid"}, b"", 400),
            (operator, b'{"a":1,"a":2}', 422),
        )
        for headers, body, status in cases:
            with self.subTest(status=status):
                response = client.post("/v1/policy/replay", headers=headers, content=body)
                self.assertEqual(response.status_code, status, response.text)
                self.assert_safety(response)

    def test_existing_conflicting_headers_are_replaced_once_and_csp_is_preserved(self):
        messages = []

        async def downstream(scope, receive, send):
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [
                        (b"Cache-Control", b"public, max-age=3600"),
                        (b"cache-control", b"private"),
                        (b"X-Content-Type-Options", b"other"),
                        (b"Referrer-Policy", b"unsafe-url"),
                        (b"content-security-policy", b"default-src 'none'"),
                        (b"set-cookie", b"one=value"),
                        (b"set-cookie", b"two=value"),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": b"safe"})

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            messages.append(message)

        asyncio.run(
            Gateway(downstream, self.settings)(
                {"type": "http", "path": "/", "method": "GET", "headers": []}, receive, send
            )
        )
        headers = messages[0]["headers"]
        for key, expected in (
            (b"cache-control", b"no-store"),
            (b"x-content-type-options", b"nosniff"),
            (b"referrer-policy", b"no-referrer"),
        ):
            self.assertEqual([value for name, value in headers if name.lower() == key], [expected])
        self.assertIn((b"content-security-policy", b"default-src 'none'"), headers)
        self.assertEqual(sum(key == b"set-cookie" for key, _ in headers), 2)
        self.assertEqual(messages[1]["body"], b"safe")

    def test_non_http_scopes_are_forwarded_without_receiving_or_wrapping_messages(self):
        seen = []

        async def downstream(scope, receive, send):
            seen.append(scope["type"])
            await send({"type": "lifespan.startup.complete"})

        async def receive():
            self.fail("Gateway must not consume lifespan messages")

        async def send(message):
            seen.append(message)

        asyncio.run(Gateway(downstream, self.settings)({"type": "lifespan"}, receive, send))
        self.assertEqual(seen, ["lifespan", {"type": "lifespan.startup.complete"}])
