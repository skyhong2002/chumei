"""Credential migration must preserve existing tokens without any OS key store."""
import base64
import hashlib
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import apify_contributions
import auth_server


class CredentialConfigTests(unittest.TestCase):
    def test_missing_settings_do_not_start_keychain_or_any_subprocess(self):
        with patch.object(auth_server, "load_env", return_value={}), \
             patch.object(apify_contributions, "load_env", return_value={}), \
             patch.object(subprocess, "Popen", side_effect=AssertionError("OS key store accessed")):
            config = auth_server.AuthConfig.from_env()
            self.assertFalse(config.configured)
            self.assertFalse(config.google_configured)
            self.assertEqual(config.feed_signing_key, "")
            self.assertFalse(apify_contributions.encryption_available())
            with self.assertRaisesRegex(RuntimeError, "not configured"):
                apify_contributions.encrypt_token("apify_api_" + "x" * 40)

    def test_explicit_env_credentials_win_and_trim_whitespace(self):
        env = {
            "CHUMEI_NYCU_OAUTH_CLIENT_ID": " nycu-id ",
            "CHUMEI_NYCU_OAUTH_CLIENT_SECRET": " oauth-secret ",
            "CHUMEI_GOOGLE_OAUTH_CLIENT_ID": " google-id ",
            "CHUMEI_GOOGLE_OAUTH_CLIENT_SECRET": " google-secret ",
            "CHUMEI_FEED_SIGNING_KEY": " feed-secret ",
            "CHUMEI_APIFY_CONTRIBUTION_KEY": " contribution-secret ",
        }
        with patch.object(auth_server, "load_env", return_value=env), \
             patch.object(apify_contributions, "load_env", return_value=env), \
             patch.object(subprocess, "Popen", side_effect=AssertionError("OS key store accessed")):
            config = auth_server.AuthConfig.from_env()
            self.assertEqual((config.client_id, config.client_secret), ("nycu-id", "oauth-secret"))
            self.assertEqual((config.google_client_id, config.google_client_secret), ("google-id", "google-secret"))
            self.assertEqual(config.feed_signing_key, "feed-secret")
            self.assertEqual(apify_contributions.encryption_secret(), "contribution-secret")

    def test_pinning_effective_keys_preserves_old_feed_and_encrypted_token(self):
        oauth_secret = "fixture-original-oauth-secret"
        expected_feed_key = hashlib.sha256(("chumei-saved-feed-v1\0" + oauth_secret).encode()).hexdigest()
        # Encrypt with the pre-migration documented derivation, independently of the implementation.
        old_fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(
            ("chumei-apify-contributions-v1\0" + oauth_secret).encode()).digest()))
        plaintext = "apify_api_" + "x" * 40
        ciphertext = old_fernet.encrypt(plaintext.encode()).decode()
        fallback_env = {"CHUMEI_NYCU_OAUTH_CLIENT_SECRET": oauth_secret}
        with patch.object(auth_server, "load_env", return_value=fallback_env), \
             patch.object(apify_contributions, "load_env", return_value=fallback_env):
            config = auth_server.AuthConfig.from_env()
            self.assertEqual(config.feed_signing_key, expected_feed_key)
            self.assertEqual(apify_contributions.encryption_secret(), oauth_secret)
            self.assertEqual(apify_contributions.decrypt_token(ciphertext), plaintext)
            old_feed_token = auth_server._saved_feed_token("a" * 24, config.feed_signing_key)
        migrated_env = {
            "CHUMEI_NYCU_OAUTH_CLIENT_SECRET": "fixture-rotated-oauth-secret",
            "CHUMEI_FEED_SIGNING_KEY": expected_feed_key,
            "CHUMEI_APIFY_CONTRIBUTION_KEY": oauth_secret,
        }
        with patch.object(auth_server, "load_env", return_value=migrated_env), \
             patch.object(apify_contributions, "load_env", return_value=migrated_env):
            config = auth_server.AuthConfig.from_env()
            self.assertEqual(auth_server._saved_feed_public_id(old_feed_token, config.feed_signing_key), "a" * 24)
            self.assertEqual(apify_contributions.decrypt_token(ciphertext), plaintext)

    def test_instagram_has_no_authenticated_backend_or_cookie_utility(self):
        import fetch_instagram
        import fetch_stories
        root = Path(__file__).resolve().parents[1]
        self.assertFalse(hasattr(fetch_stories, "load_session"))
        self.assertFalse(hasattr(fetch_instagram, "fetch_instaloader"))
        self.assertFalse((root / "scripts/refresh_ig_cookie.py").exists())
        for filename in ("requirements.in", "requirements.txt"):
            deps = (root / filename).read_text().lower()
            self.assertNotIn("instaloader", deps)
            self.assertNotIn("browser-cookie3", deps)

    def test_instagram_login_redirect_is_not_submission_content(self):
        import process_submissions as submissions
        with patch.object(submissions, "_http_get") as get:
            response = get.return_value
            response.url = "https://www.instagram.com/accounts/login/?next=/example/"
            response.headers = {"content-type": "text/html"}
            response.text = "<body>Log in to Instagram</body>"
            with self.assertRaisesRegex(RuntimeError, "登入"):
                submissions.fetch_content("https://www.instagram.com/p/Example/", {"kind": "ig_post"})
            with self.assertRaisesRegex(RuntimeError, "登入"):
                submissions.fetch_account_preview("https://www.instagram.com/example/", {"platform": "instagram"}, {})

    def test_instagram_submissions_use_only_public_html(self):
        import process_submissions as submissions
        profile = "https://www.instagram.com/example/"
        post = "https://www.instagram.com/p/Example/"
        page = {"title": "Example", "text": "public"}
        with patch.object(submissions, "fetch_generic", return_value=page) as fetch, \
             patch.object(submissions.requests, "get", side_effect=AssertionError("RSSHub")), \
             patch.object(subprocess, "Popen", side_effect=AssertionError("cookie reader")):
            self.assertEqual(submissions.fetch_account_preview(profile, {"platform": "instagram", "handle": "example"}, {}), ("Example", ["public"]))
            fetch.assert_called_once_with(profile)
            self.assertEqual(submissions.fetch_content(post, {"kind": "ig_post", "post_id": "Example"}), page)
            fetch.assert_called_with(post)


if __name__ == "__main__":
    unittest.main()
