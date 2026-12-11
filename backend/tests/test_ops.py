"""Production operations: JSON logs, readiness check, backup job, and the
consistency of the production compose/proxy configuration."""

import gzip
import json
import logging
import logging.config
import os
import re
import sqlite3
import stat
import time
from pathlib import Path

import pytest

import backup
from logjson import JsonFormatter

ROOT = Path(__file__).resolve().parents[2]


# -- structured logs -----------------------------------------------------------

def _record(name, msg, args=()):
    return logging.LogRecord(name, logging.INFO, __file__, 1, msg, args, None)


def test_json_formatter_access_line():
    rec = _record("uvicorn.access", '%s - "%s %s HTTP/%s" %d', ("203.0.113.9:5000", "GET", "/api/health", "1.1", 200))
    out = json.loads(JsonFormatter().format(rec))
    assert out["msg"] == "request" and out["method"] == "GET" and out["path"] == "/api/health"
    assert out["status"] == 200 and out["level"] == "info" and out["ts"].endswith("Z")


def test_json_formatter_extra_fields_and_exceptions():
    rec = _record("hco.backup", "backup done")
    rec.file, rec.bytes = "x.db.gz", 123
    try:
        raise ValueError("boom")
    except ValueError:
        import sys
        rec.exc_info = sys.exc_info()
    out = json.loads(JsonFormatter().format(rec))
    assert out["file"] == "x.db.gz" and out["bytes"] == 123 and "ValueError: boom" in out["exc"]


def test_uvicorn_log_config_loads():
    config = json.loads((ROOT / "backend" / "log_config.json").read_text())
    logging.config.dictConfig(config)
    assert isinstance(logging.getLogger("uvicorn.access").handlers[0].formatter, JsonFormatter)
    logging.config.dictConfig({"version": 1, "disable_existing_loggers": False})


# -- readiness -----------------------------------------------------------------

def test_ready(client):
    r = client.get("/api/health/ready")
    assert r.status_code == 200 and r.json()["status"] == "ready"


def test_not_ready_when_database_fails(client, monkeypatch, tmp_path):
    import db
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "missing-dir" / "x.db"))
    r = client.get("/api/health/ready")
    assert r.status_code == 503 and r.json() == {"status": "unavailable"}


# -- backups -------------------------------------------------------------------

def _make_db(path):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    conn.executemany("INSERT INTO t (v) VALUES (?)", [(f"row{i}",) for i in range(100)])
    conn.commit()
    conn.close()


def test_backup_is_consistent_compressed_and_private(tmp_path):
    src = tmp_path / "live.db"
    _make_db(src)
    before = src.read_bytes()
    out = backup.backup_once(str(src), str(tmp_path / "b"), now=0)
    assert out.name == "hco_study_19700101T000000Z.db.gz"
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    restored = tmp_path / "restored.db"
    restored.write_bytes(gzip.decompress(out.read_bytes()))
    assert sqlite3.connect(restored).execute("SELECT COUNT(*) FROM t").fetchone()[0] == 100
    assert src.read_bytes() == before  # the live database is untouched
    assert [p.name for p in (tmp_path / "b").iterdir()] == [out.name]  # no temp files left


def test_backup_of_missing_database_fails(tmp_path):
    with pytest.raises(FileNotFoundError):
        backup.backup_once(str(tmp_path / "nope.db"), str(tmp_path / "b"))
    assert not list((tmp_path / "b").glob("*.gz"))


def test_prune_keeps_recent_and_a_minimum(tmp_path):
    now = time.time()
    names = []
    for days in (40, 30, 20, 10, 1):
        name = tmp_path / time.strftime("hco_study_%Y%m%dT%H%M%SZ.db.gz", time.gmtime(now - days * 86400))
        name.write_bytes(b"x")
        os.utime(name, (now - days * 86400,) * 2)
        names.append(name)
    (tmp_path / "unrelated.txt").write_text("keep")
    removed = backup.prune(str(tmp_path), keep_days=14, keep_min=3, now=now)
    assert sorted(removed) == sorted(names[:2])  # 40 and 30 days; 20 days is among the newest 3
    assert (tmp_path / "unrelated.txt").exists()
    assert len(list(tmp_path.glob("*.db.gz"))) == 3


def test_run_once_writes_health_marker(tmp_path, monkeypatch):
    src = tmp_path / "live.db"
    _make_db(src)
    monkeypatch.setenv("HCO_DB_PATH", str(src))
    monkeypatch.setenv("HCO_BACKUP_DIR", str(tmp_path / "b"))
    target = backup.run_once()
    marker = json.loads((tmp_path / "b" / ".last_success").read_text())
    assert marker["file"] == target.name and time.time() - marker["at"] < 60


# -- production configuration ----------------------------------------------------

PROD = (ROOT / "docker-compose.prod.yml").read_text()
NGINX_MAIN = (ROOT / "deploy" / "nginx" / "nginx.conf").read_text()
CADDY = (ROOT / "deploy" / "Caddyfile").read_text()


def _services():
    """Service name -> its block of lines, from the top-level `services:` map."""
    out, name = {}, None
    section = PROD.split("\nservices:\n")[1].split("\nnetworks:\n")[0]
    for line in section.splitlines():
        m = re.match(r"^  ([\w-]+):$", line)
        if m:
            name = m.group(1)
            out[name] = ""
        elif name:
            out[name] += line + "\n"
    return out


def _subnets():
    return dict(re.findall(r"\n  (\w+):\n(?:    .*\n)*?        - subnet: ([\d./]+)", PROD))


def test_only_caddy_publishes_ports():
    publishing = [n for n, body in _services().items() if re.search(r"^    ports:", body, re.M)]
    assert publishing == ["caddy"]
    assert "8000:8000" not in PROD


def test_proxy_trust_chain_is_pinned():
    nets = _subnets()
    assert set(nets) == {"edge", "internal"}
    # nginx trusts X-Forwarded-For only from Caddy's network ...
    assert f"set_real_ip_from {nets['edge']};" in NGINX_MAIN
    assert NGINX_MAIN.count("set_real_ip_from") == 1
    # ... and the backend trusts X-Real-IP only from nginx's network.
    assert f"HCO_TRUSTED_PROXIES: {nets['internal']}" in PROD
    assert "internal: true" in PROD


def test_secrets_are_required_not_defaulted():
    for name in ("HCO_ADMIN_PASSWORD", "HCO_SERVER_SECRET", "HCO_SIGNING_KEY", "HCO_COMPLETION_CODE", "HCO_DOMAIN"):
        assert re.search(rf"\$\{{{name}:\?", PROD), name
    example = (ROOT / ".env.production.example").read_text()
    for name in ("HCO_ADMIN_PASSWORD", "HCO_SERVER_SECRET", "HCO_SIGNING_KEY"):
        assert re.search(rf"^{name}=$", example, re.M), f"{name} must be empty in the example"
    assert ".env.production" in (ROOT / ".gitignore").read_text().split()


def test_every_service_has_healthcheck_and_log_rotation():
    services = _services()
    assert set(services) == {"caddy", "hco-frontend", "hco-backend", "hco-backup"}
    for name, body in services.items():
        assert "healthcheck:" in body, name
        assert "logging: *logging" in body, name
    assert "/api/health/ready" in PROD
    assert "format json" in CADDY and "access_log /dev/stdout hco_json" in NGINX_MAIN
    assert "HCO_LOG_FORMAT: json" in PROD


def test_backup_reads_data_volume_read_only():
    backup_block = _services()["hco-backup"]
    assert "hco-db-data:/data:ro" in backup_block and "network_mode: none" in backup_block


def test_demo_page_not_served_in_production():
    assert re.search(r"@demo path /demo/\*\s+respond @demo 404", CADDY)
