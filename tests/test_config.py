import pytest
from pydantic import ValidationError

from vigil.config import HttpMonitor, TcpMonitor, load_config


def write(tmp_path, text):
    path = tmp_path / "monitors.yaml"
    path.write_text(text)
    return path


def test_loads_each_monitor_type_with_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("SLACK_URL", "https://hooks.slack.test/abc")
    config = load_config(
        write(
            tmp_path,
            """
# Secrets look like ${LIKE_THIS} and are read from the environment.
monitors:
  - name: api
    type: http
    url: https://example.com/health
    contains: ok
  - name: db
    type: tcp
    host: db.internal
    port: 5432
  - name: cert
    type: tls
    host: example.com
alerts:
  - type: slack
    url: ${SLACK_URL}
""",
        ),
    )
    api, db, cert = config.monitors
    assert isinstance(api, HttpMonitor) and api.fail_after == 3 and api.interval == 60
    assert isinstance(db, TcpMonitor) and db.target == "db.internal:5432"
    assert cert.port == 443 and cert.min_days == 14
    assert config.alerts[0].url == "https://hooks.slack.test/abc"


def test_rejects_duplicate_names_bad_urls_and_missing_env(tmp_path):
    with pytest.raises(ValidationError, match="duplicate"):
        load_config(
            write(
                tmp_path,
                "monitors:\n"
                "  - {name: a, type: tcp, host: x, port: 1}\n"
                "  - {name: a, type: tcp, host: y, port: 2}\n",
            )
        )
    with pytest.raises(ValidationError, match="http"):
        load_config(write(tmp_path, "monitors:\n  - {name: a, type: http, url: ftp://x}\n"))
    with pytest.raises(ValueError, match="NOT_SET_ANYWHERE"):
        load_config(write(tmp_path, "alerts:\n  - {type: webhook, url: '${NOT_SET_ANYWHERE}'}\n"))


def test_empty_file_is_an_empty_config(tmp_path):
    assert load_config(write(tmp_path, "")).monitors == []
