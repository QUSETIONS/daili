from __future__ import annotations

import json
from pathlib import Path
import unittest


class MonitoringDashboardTemplateTest(unittest.TestCase):
    def test_dashboard_template_has_ops_grade_panels(self) -> None:
        dashboard_path = Path(__file__).resolve().parents[1] / "deploy" / "monitoring" / "grafana" / "dashboards" / "proxy-pool-dashboard.json"
        dashboard = json.loads(dashboard_path.read_text(encoding="utf-8"))

        panel_types = [panel["type"] for panel in dashboard["panels"]]

        self.assertGreaterEqual(len(panel_types), 5)
        self.assertIn("stat", panel_types)
        self.assertIn("timeseries", panel_types)
        self.assertIn("bargauge", panel_types)
        self.assertIn("table", panel_types)

