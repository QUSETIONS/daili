# Monitoring Template

This folder contains a self-contained Prometheus + Grafana stack for the proxy pool service.

## Services

- `api`: proxy pool API with `/metrics`
- `worker`: background worker
- `prometheus`: scrapes `api:8000/metrics`
- `alertmanager`: receives Grafana-managed alert notifications
- `grafana`: ships with a pre-provisioned Prometheus datasource and dashboard

## Start

```bash
docker compose -f deploy/monitoring/docker-compose.yml up --build
```

## Endpoints

- Grafana: http://localhost:3000
- Prometheus: http://localhost:9090
- Alertmanager: http://localhost:9093
- API metrics: http://localhost:8000/metrics
