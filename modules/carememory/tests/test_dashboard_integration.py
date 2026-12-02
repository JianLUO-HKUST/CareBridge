from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from carememory.dashboard import create_app as create_dashboard_app
from carememory.web_app import create_app
from tests.test_demo_service import _seed_live


class DashboardIntegrationTests(unittest.TestCase):
    def test_demo_shell_and_prefixed_dashboard_routes(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            _seed_live(root)
            client = create_app(
                project_root=root,
                as_of="2026-08-31",
                config_path=root / "missing-deepseek.toml",
            ).test_client()

            demo_response = client.get("/")
            demo_html = demo_response.get_data(as_text=True)
            demo_response.close()
            self.assertIn('id="phone"', demo_html)
            self.assertIn('id="site-switcher"', demo_html)
            self.assertIn('href="/dashboard/"', demo_html)
            self.assertIn('target="_blank"', demo_html)

            dashboard = client.get("/dashboard/")
            self.assertEqual(dashboard.status_code, 200)
            dashboard_html = dashboard.get_data(as_text=True)
            self.assertIn('window.CAREMEMORY_DASHBOARD_BASE="/dashboard"', dashboard_html)
            self.assertIn('href="/dashboard/clusters"', dashboard_html)
            self.assertIn('href="/dashboard/t/events"', dashboard_html)
            self.assertIn('href="/dashboard/static/css/dashboard.css"', dashboard_html)
            self.assertIn('href="/" target="_blank"', dashboard_html)

            for path in (
                "/dashboard/clusters",
                "/dashboard/graph",
                "/dashboard/signals",
                "/dashboard/prompts",
                "/dashboard/t/events",
                "/dashboard/t/events?q=手工",
                "/dashboard/static/js/common.js",
                "/dashboard/static/css/dashboard.css",
                "/dashboard/api/clusters",
                "/dashboard/api/graph",
                "/dashboard/api/signals",
                "/dashboard/api/prompts",
                "/dashboard/api/residents",
            ):
                response = client.get(path)
                self.assertEqual(response.status_code, 200, path)
                response.get_data()
                response.close()

            overview = client.get("/dashboard/api/overview").get_json()
            self.assertEqual(overview["counts"]["residents"], 1)
            client.post("/api/session/finish")

    def test_dashboard_tracks_current_demo_copy_and_reset(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            _seed_live(root)
            client = create_app(
                project_root=root,
                as_of="2026-08-31",
                config_path=root / "missing-deepseek.toml",
            ).test_client()

            baseline = client.get("/dashboard/api/overview").get_json()["counts"]["intakes"]
            note_response = client.post(
                "/api/notes",
                json={"note": "王奶奶今天在活动室坐了一会儿。", "as_of": "2026-08-31"},
            )
            self.assertEqual(note_response.status_code, 200)
            updated = client.get("/dashboard/api/overview").get_json()["counts"]["intakes"]
            self.assertEqual(updated, baseline + 1)

            reset_response = client.post("/api/session/reset")
            self.assertEqual(reset_response.status_code, 200)
            after_reset = client.get("/dashboard/api/overview").get_json()["counts"]["intakes"]
            self.assertEqual(after_reset, baseline)
            client.post("/api/session/finish")

    def test_standalone_dashboard_keeps_root_routes(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            db_path = _seed_live(root)
            client = create_dashboard_app(db_path).test_client()

            page = client.get("/")
            self.assertEqual(page.status_code, 200)
            html = page.get_data(as_text=True)
            self.assertIn('window.CAREMEMORY_DASHBOARD_BASE=""', html)
            self.assertIn('href="/static/css/dashboard.css"', html)
            self.assertEqual(client.get("/api/overview").status_code, 200)
            self.assertEqual(client.get("/t/events").status_code, 200)
            static_response = client.get("/static/js/common.js")
            self.assertEqual(static_response.status_code, 200)
            static_response.get_data()
            static_response.close()


if __name__ == "__main__":
    unittest.main()
