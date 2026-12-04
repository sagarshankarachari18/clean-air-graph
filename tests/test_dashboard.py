"""Dashboard tests with Streamlit's test runner.

The offline test needs no database. The second test needs a running Neo4j with the
synthetic demo loaded (README, Role 3) and is opt-in:
    RUN_DASHBOARD_INTEGRATION=1 python -m unittest tests.test_dashboard -v
"""
import datetime
import os
import unittest
from pathlib import Path
from unittest import mock

try:
    from streamlit.testing.v1 import AppTest
except ImportError:  # streamlit is only in dashboard/requirements.txt
    AppTest = None

APP = str(Path(__file__).resolve().parents[1] / "dashboard" / "app.py")


@unittest.skipIf(AppTest is None, "streamlit not installed")
class DashboardTests(unittest.TestCase):
    def test_without_database_shows_a_clear_error(self):
        import streamlit as st
        st.cache_resource.clear()  # forget a database connection from an earlier test
        closed_port = {"NEO4J_URI": "bolt://127.0.0.1:1", "NEO4J_USER": "neo4j", "NEO4J_PASSWORD": "unused"}
        with mock.patch.dict(os.environ, closed_port):
            app = AppTest.from_file(APP, default_timeout=60).run()
        self.assertEqual(len(app.exception), 0)
        self.assertIn("Cannot connect to Neo4j", app.error[0].value)

    @unittest.skipUnless(os.getenv("RUN_DASHBOARD_INTEGRATION") == "1", "needs Neo4j with the synthetic demo")
    def test_synthetic_demo_on_17_october(self):
        app = AppTest.from_file(APP, default_timeout=120).run()
        app.sidebar.date_input[0].set_value(datetime.date(2026, 10, 17)).run()
        self.assertEqual(len(app.exception), 0)

        metrics = {m.label: m.value for m in app.metric}
        self.assertEqual(metrics["Districts with an active episode"], "3")
        self.assertIn("Centrs · Grīziņkalns · Purvciems", [m.value for m in app.markdown])
        episodes, overlaps = (table.value for table in app.dataframe)
        self.assertEqual(len(episodes), 5)
        self.assertEqual(len(overlaps), 6)


if __name__ == "__main__":
    unittest.main()
