import io
import os
import re
import unittest
from unittest.mock import patch

from werkzeug.security import generate_password_hash

import server


class CsvAnalysisTests(unittest.TestCase):
    def setUp(self):
        server.sessions.clear()
        self.client = server.app.test_client()
        self.csv_text = (
            "Region,Sales,Units,Product\n"
            "North,1200,4,Alpha\n"
            "South,800,2,Beta\n"
            "East,600,3,Gamma\n"
            "West,1500,5,Alpha\n"
            "North,950,3,Beta\n"
        )
        self.rows, self.columns = server.parse_csv_text(self.csv_text)
        self.profile = server.profile_data(self.rows, self.columns)

    def test_profile_counts_rows_columns_and_numeric_totals(self):
        self.assertEqual(self.profile["rows"], 5)
        self.assertEqual(self.profile["columns"], 4)
        self.assertEqual(self.profile["numeric"]["Sales"]["total"], 5050.0)
        self.assertEqual(self.profile["numeric"]["Units"]["average"], 3.4)

    def test_grouped_answer_finds_highest_region(self):
        answer = server.answer_question(
            self.rows, self.columns, "Show sales by region and highest", self.profile
        )
        self.assertIn("North (2150.0)", answer)

    def test_chart_is_grouped_and_ranked(self):
        chart = server.build_chart_data(self.rows, self.columns, self.profile)
        self.assertEqual(chart["metric"], "Sales")
        self.assertEqual(chart["category"], "Region")
        self.assertEqual(chart["labels"][0], "North")
        self.assertEqual(chart["values"][0], 2150.0)

    def test_analyze_endpoint_returns_report_and_chart(self):
        response = self.client.post(
            "/api/analyze",
            data={
                "file": (io.BytesIO(self.csv_text.encode("utf-8")), "sales.csv"),
                "question": "Show sales by region and highest",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertIn("id", payload)
        self.assertEqual(payload["chart"]["labels"][0], "North")
        report = self.client.get(payload["report_url"])
        self.assertEqual(report.status_code, 200)
        self.assertIn("application/json", report.content_type)

    def test_empty_upload_is_rejected(self):
        response = self.client.post("/api/analyze", data={}, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 400)

    def test_owner_login_protects_dashboard_and_api(self):
        password_hash = generate_password_hash("test-only-password")
        settings = {
            "OWNER_USERNAME": "test-owner",
            "OWNER_PASSWORD_HASH": password_hash,
            "SECRET_KEY": "test-session-secret",
        }
        with patch.dict(os.environ, settings):
            server.app.secret_key = settings["SECRET_KEY"]
            server.app.config["SESSION_COOKIE_SECURE"] = False
            client = server.app.test_client()

            dashboard = client.get("/")
            self.assertEqual(dashboard.status_code, 302)
            self.assertIn("/login", dashboard.headers["Location"])

            denied = client.post("/api/chat", json={"message": "hello"})
            self.assertEqual(denied.status_code, 401)

            login_page = client.get("/login")
            self.assertEqual(login_page.status_code, 200)
            match = re.search(
                r'name="csrf_token" value="([^"]+)"',
                login_page.get_data(as_text=True),
            )
            self.assertIsNotNone(match)

            signed_in = client.post(
                "/login",
                data={
                    "csrf_token": match.group(1),
                    "username": "test-owner",
                    "password": "test-only-password",
                },
            )
            self.assertEqual(signed_in.status_code, 302)
            self.assertEqual(client.get("/").status_code, 200)


    def test_general_chat_requires_groq_key(self):
        settings = {
            "GROQ_API_KEY": "",
            "OWNER_USERNAME": "",
            "OWNER_PASSWORD_HASH": "",
        }
        with patch.dict(os.environ, settings):
            response = self.client.post("/api/chat", json={"message": "Explain photosynthesis"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("GROQ_API_KEY", response.get_json()["error"])

    def test_general_chat_calls_configured_model_and_returns_answer(self):
        settings = {
            "GROQ_API_KEY": "test-key-not-real",
            "GROQ_MODEL": "openai/gpt-oss-20b",
            "OWNER_USERNAME": "",
            "OWNER_PASSWORD_HASH": "",
        }
        fake_response = type("FakeResponse", (), {
            "__enter__": lambda self: self,
            "__exit__": lambda self, *args: None,
            "read": lambda self: b'{"choices":[{"message":{"content":"Photosynthesis turns light into chemical energy."}}]}',
        })()
        with patch.dict(os.environ, settings):
            with patch("server.urllib.request.urlopen", return_value=fake_response) as mocked:
                response = self.client.post(
                    "/api/chat",
                    json={
                        "message": "Explain photosynthesis",
                        "history": [{"role": "user", "content": "What is a plant?"}],
                    },
                )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Photosynthesis", response.get_json()["answer"])
        request = mocked.call_args.args[0]
        self.assertIn("Bearer test-key-not-real", request.headers["Authorization"])
        payload = __import__("json").loads(request.data.decode("utf-8"))
        self.assertEqual(payload["model"], "openai/gpt-oss-20b")
        self.assertEqual(payload["messages"][-1]["content"], "Explain photosynthesis")


if __name__ == "__main__":
    unittest.main()
