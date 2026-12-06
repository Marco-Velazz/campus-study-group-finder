"""Database-free route, integration-link, and preview-boundary smoke tests."""

import os
import unittest
from html.parser import HTMLParser
from unittest.mock import patch
from urllib.parse import urlsplit

from flask import flash, render_template

with patch("dotenv.load_dotenv"):
    from app import create_app
from db import get_connection


class PageParser(HTMLParser):
    """Collect navigation, assets, and forms without dependencies."""

    def __init__(self, html):
        super().__init__()
        self.links = []
        self.assets = []
        self.ids = []
        self.forms = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag == "a" and "href" in attrs:
            self.links.append(attrs["href"])
        if tag == "link" and attrs.get("rel") == "stylesheet":
            self.assets.append(attrs["href"])
        if tag == "script" and "src" in attrs:
            self.assets.append(attrs["src"])
        if tag == "form":
            self.forms.append(attrs)


class RouteTests(unittest.TestCase):
    pages = (
        "/", "/login", "/register", "/groups", "/groups/create",
        "/groups/1", "/groups/1/edit",
    )

    def setUp(self):
        # Ignore developer-local .env files, and prohibit all real MySQL calls.
        self.env_patch = patch.dict(os.environ, {}, clear=True)
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.dotenv_patch = patch("app.load_dotenv")
        self.dotenv_patch.start()
        self.addCleanup(self.dotenv_patch.stop)
        self.connector_patch = patch("mysql.connector.connect", side_effect=AssertionError("Preview attempted a database connection"))
        self.connect = self.connector_patch.start()
        self.addCleanup(self.connector_patch.stop)
        self.app = create_app({"TESTING": True})
        self.client = self.app.test_client()

    def test_blueprints_register_without_database_or_secret(self):
        self.assertEqual(set(self.app.blueprints), {"auth", "groups", "memberships", "collaboration"})
        self.assertIsNone(self.app.secret_key)
        self.connect.assert_not_called()

    def test_all_pages_render_without_database_or_login(self):
        for path in self.pages:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b'lang="en"', response.data)
                self.assertIn(b'name="viewport"', response.data)
                self.assertNotIn("Set-Cookie", response.headers)
        self.connect.assert_not_called()

    def test_navigation_assets_and_section_anchors_resolve(self):
        for path in (*self.pages, "/missing"):
            page = PageParser(self.client.get(path).get_data(as_text=True))
            for asset in page.assets:
                with self.subTest(path=path, asset=asset):
                    with self.client.get(asset) as response:
                        self.assertEqual(response.status_code, 200)
            for link in page.links:
                target = urlsplit(link)
                if target.scheme or target.netloc:
                    continue
                with self.subTest(path=path, link=link):
                    target_path = target.path or path
                    if target_path == "/missing":
                        target_page = page
                    else:
                        response = self.client.get(target_path, follow_redirects=True)
                        self.assertEqual(response.status_code, 200)
                        target_page = PageParser(response.get_data(as_text=True))
                    if target.fragment:
                        self.assertIn(target.fragment, target_page.ids)

    def test_feature_routes_show_development_notice_without_forms(self):
        for path in ("/groups", "/groups/create", "/groups/1", "/groups/1/edit", "/groups/999", "/groups/999/edit"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"<h1>Under development</h1>", response.data)
                self.assertIn(b"Return home", response.data)
                page = PageParser(response.get_data(as_text=True))
                self.assertEqual(page.forms, [])
                self.assertEqual(len(page.ids), len(set(page.ids)))

    def test_placeholder_write_requests_are_not_implemented(self):
        for path in ("/", "/groups", "/groups/create", "/groups/1", "/groups/1/edit"):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path, data={"name": "Smoke test"}).status_code, 405)
        self.connect.assert_not_called()

    def test_unknown_paths_return_styled_404(self):
        for path in ("/missing", "/groups/not-an-id"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 404)
                self.assertIn(b"Return home", response.data)

    def test_flash_messages_render_as_escaped_text(self):
        # Ephemeral test-only signing key, never a deployed fallback key.
        self.app.secret_key = os.urandom(32)
        with self.app.test_request_context("/"):
            flash("<script>unsafe()</script>", "error")
            html = render_template("index.html")
            self.assertIn("&lt;script&gt;unsafe()&lt;/script&gt;", html)
            self.assertIn("alert-error", html)


class ConnectionHelperTests(unittest.TestCase):
    def test_missing_configuration_fails_before_connecting(self):
        with patch.dict(os.environ, {}, clear=True), patch("mysql.connector.connect") as connect:
            with self.assertRaisesRegex(RuntimeError, "Missing MySQL configuration"):
                get_connection()
            connect.assert_not_called()

    def test_explicit_connection_uses_environment_and_no_autocommit(self):
        configuration = {"DB_HOST": "example.invalid", "DB_PORT": "3307", "DB_USER": "test-user", "DB_PASSWORD": "mock-only", "DB_NAME": "study_group_finder"}
        with patch.dict(os.environ, configuration, clear=True), patch("mysql.connector.connect") as connect:
            self.assertIs(get_connection(), connect.return_value)
            connect.assert_called_once_with(host="example.invalid", port=3307, user="test-user", password="mock-only", database="study_group_finder", connection_timeout=5, autocommit=False, time_zone="+00:00")

    def test_invalid_ports_never_connect(self):
        configuration = {"DB_HOST": "example.invalid", "DB_USER": "test-user", "DB_PASSWORD": "mock-only", "DB_NAME": "study_group_finder"}
        for port in ("invalid", "0", "65536", ""):
            with self.subTest(port=port), patch.dict(os.environ, {**configuration, "DB_PORT": port}, clear=True), patch("mysql.connector.connect") as connect:
                with self.assertRaisesRegex(RuntimeError, "DB_PORT"):
                    get_connection()
                connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
