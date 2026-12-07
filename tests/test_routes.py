"""Database-free route, integration-link, and preview-boundary smoke tests."""

import os
import re
import unittest
from html.parser import HTMLParser
from unittest.mock import MagicMock, patch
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
        "/", "/login", "/register", "/groups", "/groups/1",
    )

    def setUp(self):
        # Ignore developer-local .env files, and prohibit all real MySQL calls.
        self.env_patch = patch.dict(os.environ, {}, clear=True)
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.dotenv_patch = patch("app.load_dotenv")
        self.dotenv_patch.start()
        self.addCleanup(self.dotenv_patch.stop)
        self.connector_patch = patch(
            "mysql.connector.connect",
            side_effect=AssertionError("A real database connection was attempted"),
        )
        self.real_connect = self.connector_patch.start()
        self.addCleanup(self.connector_patch.stop)
        self.group_connections = []
        self.group_connection_patch = patch(
            "routes.groups.get_connection",
            side_effect=self.make_group_connection,
        )
        self.group_connection_patch.start()
        self.addCleanup(self.group_connection_patch.stop)
        self.app = create_app(
            {"TESTING": True, "SECRET_KEY": "route-tests-only"}
        )
        self.client = self.app.test_client()

    def make_group_connection(self):
        connection = MagicMock()
        cursor = MagicMock()
        connection.cursor.return_value = cursor
        connection.test_cursor = cursor

        course = {
            "course_id": 42,
            "department": "CS",
            "course_number": "4750",
            "course_name": "Database Systems",
        }
        group = {
            "group_id": 1,
            "creator_id": 7,
            "course_id": 42,
            "group_name": "Database Study Group",
            "description": "Review database topics.",
            "topic": "Indexing",
            "maximum_size": 5,
            "member_count": 2,
            "department": "CS",
            "course_number": "4750",
            "course_name": "Database Systems",
            "creator_name": "Test Creator",
        }

        def execute(sql, parameters=None):
            normalized_sql = " ".join(sql.split())
            if "WHERE sg.group_id = %s" in normalized_sql:
                cursor.fetchone.return_value = group
            elif normalized_sql.startswith(
                "SELECT creator_id, maximum_size FROM StudyGroups"
            ):
                cursor.fetchone.return_value = {
                    "creator_id": 7,
                    "maximum_size": 5,
                }
            elif "COUNT(*) AS member_count" in normalized_sql:
                cursor.fetchone.return_value = {"member_count": 2}
            elif normalized_sql.startswith("SELECT course_id FROM Courses"):
                cursor.fetchone.return_value = {"course_id": 42}
            elif normalized_sql.startswith("SELECT DISTINCT department"):
                cursor.fetchall.return_value = [{"department": "CS"}]
            elif normalized_sql.startswith(
                "SELECT course_id, department, course_number, course_name"
            ):
                cursor.fetchall.return_value = [course]
            elif "FROM StudyGroups sg" in normalized_sql:
                cursor.fetchall.return_value = [group]

        cursor.execute.side_effect = execute
        cursor.lastrowid = 91
        self.group_connections.append(connection)
        return connection

    def set_logged_in_user(self, user_id=7):
        with self.client.session_transaction() as test_session:
            test_session["user_id"] = user_id

    def test_blueprints_register_without_database_or_secret(self):
        self.assertEqual(set(self.app.blueprints), {"auth", "groups", "memberships", "collaboration"})
        self.assertEqual(self.app.secret_key, "route-tests-only")
        preview_app = create_app({"TESTING": True})
        self.assertIsNone(preview_app.secret_key)
        self.real_connect.assert_not_called()

    def test_public_pages_render_with_mocked_group_queries(self):
        for path in self.pages:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b'lang="en"', response.data)
                self.assertIn(b'name="viewport"', response.data)
        self.real_connect.assert_not_called()

    def test_authenticated_group_forms_render(self):
        self.set_logged_in_user()

        create_response = self.client.get("/groups/create")
        self.assertEqual(create_response.status_code, 200)
        self.assertIn(b"Create a group", create_response.data)

        edit_response = self.client.get("/groups/1/edit")
        self.assertEqual(edit_response.status_code, 200)
        self.assertIn(b"Edit group", edit_response.data)
        self.assertIn(b"Delete group", edit_response.data)
        self.real_connect.assert_not_called()

    def test_group_discovery_uses_parameterized_filters(self):
        response = self.client.get(
            "/groups?department=CS&topic=database&availability=open"
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Database Study Group", response.data)
        connection = self.group_connections[-1]
        sql, parameters = connection.test_cursor.execute.call_args.args
        self.assertIn("AND c.department = %s", sql)
        self.assertIn("AND sg.topic LIKE %s", sql)
        self.assertIn("HAVING COUNT(DISTINCT p.user_id) < sg.maximum_size", sql)
        self.assertEqual(parameters, (None, None, "CS", "%database%"))

    def test_create_group_requires_csrf_and_commits_related_rows(self):
        self.set_logged_in_user()
        form_response = self.client.get("/groups/create")
        token_match = re.search(
            rb'name="csrf_token" value="([^"]+)"',
            form_response.data,
        )
        self.assertIsNotNone(token_match)

        invalid_response = self.client.post(
            "/groups/create",
            data={"group_name": "Missing CSRF"},
        )
        self.assertEqual(invalid_response.status_code, 400)

        response = self.client.post(
            "/groups/create",
            data={
                "csrf_token": token_match.group(1).decode(),
                "course_id": "42",
                "group_name": "Route Test Group",
                "maximum_size": "5",
                "meeting_date": "2030-01-02",
                "start_time": "14:00",
                "end_time": "15:00",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/my-groups")
        connection = self.group_connections[-1]
        connection.commit.assert_called_once()
        executed_sql = [
            call.args[0]
            for call in connection.test_cursor.execute.call_args_list
        ]
        self.assertTrue(any("INSERT INTO StudyGroups" in sql for sql in executed_sql))
        self.assertTrue(any("INSERT INTO Participates" in sql for sql in executed_sql))
        self.assertTrue(any("INSERT INTO StudySessions" in sql for sql in executed_sql))
        self.real_connect.assert_not_called()

    def test_group_actions_reject_invalid_csrf_before_database_access(self):
        self.set_logged_in_user()
        with self.client.session_transaction() as state:
            state['_csrf'] = 'valid-test-token'
        for path in ('/groups/create', '/groups/1/edit', '/groups/1/delete'):
            for token in ('', 'wrong', '\u00e9'):
                with self.subTest(path=path, token=token):
                    response = self.client.post(path, data={'csrf_token': token})
                    self.assertEqual(response.status_code, 400)
        self.assertEqual(self.group_connections, [])

    def test_group_management_redirects_anonymous_users(self):
        for path in ("/groups/create", "/groups/1/edit"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.headers["Location"], "/login")
        self.assertEqual(self.group_connections, [])

    def test_navigation_assets_and_section_anchors_resolve(self):
        for path in (*self.pages, "/groups/create", "/groups/1/edit", "/missing"):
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

    def test_group_details_remains_under_development(self):
        for path in ("/groups/1", "/groups/999"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"<h1>Under development</h1>", response.data)
                self.assertIn(b"Return home", response.data)
                page = PageParser(response.get_data(as_text=True))
                self.assertEqual(page.forms, [])
                self.assertEqual(len(page.ids), len(set(page.ids)))

    def test_placeholder_write_requests_are_not_implemented(self):
        for path in ("/", "/groups", "/groups/1"):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path, data={"name": "Smoke test"}).status_code, 405)
        for path in ("/groups/create", "/groups/1/edit"):
            with self.subTest(path=path):
                response = self.client.post(path, data={"name": "Smoke test"})
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.headers["Location"], "/login")

    def test_unknown_paths_return_styled_404(self):
        for path in ("/missing", "/groups/not-an-id"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 404)
                self.assertIn(b"Return home", response.data)

    def test_flash_messages_render_as_escaped_text(self):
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
