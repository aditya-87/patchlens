import json
import unittest
import httpx

from lens.assistant import suggest
from lens.changes import review


def fake(line):
    def answer(request):
        assert request.url.host == "127.0.0.1"
        body = json.dumps({"line": line, "observation": "An input is reused.",
                           "test": "Call twice and compare."})
        return httpx.Response(200, json={"message": {"content": body}})
    return httpx.MockTransport(answer)


class AssistantTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(suggest("x = 1", review("x = 1"), fake(1))["status"], "ready")

    def test_hallucinated_line(self):
        self.assertEqual(suggest("x = 1", review("x = 1"), fake(97))["status"], "invalid line")

    def test_missing_service(self):
        def offline(request):
            raise httpx.ConnectError("offline")
        data = review("x=3/0")
        result = suggest("x=3/0", data, httpx.MockTransport(offline))
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(len(data["findings"]), 1)

    def test_invalid_output(self):
        mock = httpx.MockTransport(lambda request: httpx.Response(200, json={}))
        self.assertEqual(suggest("x=1", review("x=1"), mock)["status"], "invalid response")

    def test_empty_diff(self):
        self.assertEqual(suggest("", review(""))["status"], "no changes")
