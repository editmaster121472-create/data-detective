import os
import unittest
from unittest.mock import patch

import server


class CreativeSecurityTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "OWNER_USERNAME": "test-owner",
            "OWNER_PASSWORD_HASH": "test-hash",
            "SECRET_KEY": "test-secret",
        })
        self.env.start()
        server.app.secret_key = "test-secret"
        server.app.config["SESSION_COOKIE_SECURE"] = False
        self.client = server.app.test_client()

    def tearDown(self):
        self.env.stop()

    def _sign_in_test_owner(self):
        with self.client.session_transaction() as session:
            session["owner_username"] = "test-owner"
            session["task_csrf"] = "expected-token"

    def test_image_generation_requires_owner_login(self):
        response = self.client.post("/api/creative/image", data={"prompt": "A mountain"})
        self.assertEqual(response.status_code, 401)

    def test_video_generation_requires_owner_login(self):
        response = self.client.post("/api/creative/video", data={"prompt": "A mountain"})
        self.assertEqual(response.status_code, 401)

    def test_image_generation_requires_csrf(self):
        self._sign_in_test_owner()
        response = self.client.post("/api/creative/image", data={"prompt": "A mountain"})
        self.assertEqual(response.status_code, 403)

    def test_video_generation_requires_csrf(self):
        self._sign_in_test_owner()
        response = self.client.post("/api/creative/video", data={"prompt": "A mountain"})
        self.assertEqual(response.status_code, 403)

    def test_image_generation_does_not_call_provider_without_key(self):
        self._sign_in_test_owner()
        with patch.dict(os.environ, {"FAL_KEY": ""}):
            response = self.client.post(
                "/api/creative/image",
                data={"prompt": "A mountain"},
                headers={"X-CSRF-Token": "expected-token"},
            )
        self.assertEqual(response.status_code, 503)
        self.assertIn("not configured", response.get_json()["error"])


if __name__ == "__main__":
    unittest.main()
