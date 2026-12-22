import unittest
from unittest.mock import patch

from tests.local_client import LocalClient
from lens.web import app


class WebTests(unittest.TestCase):
    def setUp(self):
        self.client = LocalClient(app)

    def test_index(self):
        self.assertIn("PatchLens", self.client.get("/").text)

    def test_health(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})

    def test_filter(self):
        result = self.client.post("/api/review", json={"source": "x=2/0", "before": "x=2/0"})
        self.assertEqual(result.json()["filtered"], 1)
        self.assertEqual(result.json()["ai"]["status"], "off")

    def test_invalid(self):
        for source in ("", "(", "a"*48001):
            self.assertEqual(self.client.post("/api/review", json={"source": source}).status_code, 422)

    def test_cross_site(self):
        result = self.client.post("/api/review", json={"source": "x=1"},
                                  headers={"sec-fetch-site": "cross-site"})
        self.assertEqual(result.status_code, 403)

    @patch("lens.web.suggest", return_value={"status": "unavailable"})
    def test_ai_fallback(self, ai):
        result = self.client.post("/api/review", json={"source": "if a==None: pass", "ai": True})
        self.assertEqual(result.json()["findings"][0]["code"], "PL104")
        ai.assert_called_once()
