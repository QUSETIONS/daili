from __future__ import annotations

from pathlib import Path
import unittest


class MonitoringAlertingTemplateTest(unittest.TestCase):
    def test_alerting_template_includes_rules_contact_point_and_policy(self) -> None:
        alerting_path = Path(__file__).resolve().parents[1] / "deploy" / "monitoring" / "grafana" / "provisioning" / "alerting" / "proxy-pool-alerting.yml"
        content = alerting_path.read_text(encoding="utf-8")

        self.assertIn("apiVersion: 1", content)
        self.assertIn("groups:", content)
        self.assertIn("contactPoints:", content)
        self.assertIn("policies:", content)
        self.assertIn("proxy_pool_high_failure_rate", content)
        self.assertIn("proxy_pool_low_availability", content)
        self.assertIn("proxy_pool_average_score_drop", content)
        self.assertIn("proxy-pool-alertmanager", content)

    def test_monitoring_compose_mounts_alerting_provisioning(self) -> None:
        compose_path = Path(__file__).resolve().parents[1] / "deploy" / "monitoring" / "docker-compose.yml"
        content = compose_path.read_text(encoding="utf-8")

        self.assertIn("./grafana/provisioning/alerting:/etc/grafana/provisioning/alerting:ro", content)
        self.assertIn("alertmanager:", content)
        self.assertIn("./alertmanager/alertmanager.yml:/etc/alertmanager/alertmanager.yml:ro", content)

    def test_prometheus_datasource_has_stable_uid(self) -> None:
        datasource_path = Path(__file__).resolve().parents[1] / "deploy" / "monitoring" / "grafana" / "provisioning" / "datasources" / "datasource.yml"
        content = datasource_path.read_text(encoding="utf-8")

        self.assertIn("uid: prometheus", content)
