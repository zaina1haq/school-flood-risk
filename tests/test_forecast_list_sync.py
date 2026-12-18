"""The list of forecast runs in PostgreSQL follows the published bundles and can never disturb a refresh."""
import importlib.util
import json

import pytest

from src import config
from src import postgis_load as P


@pytest.fixture
def cli(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("refresh_cli_sync", config.ROOT / "scripts" / "refresh_forecast.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "SYNC_STATUS", tmp_path / "sync.json")
    return m


@pytest.mark.parametrize("status, code", [("published", 0), ("up_to_date", 0), ("kept_existing", 0), ("no_forecast_available", 2), ("failed", 1)])
def test_a_broken_database_changes_neither_status_nor_exit_code(cli, monkeypatch, capsys, status, code):
    def boom():
        raise RuntimeError("database gone")
    monkeypatch.setattr(cli, "refresh", lambda screening: {"status": status})
    monkeypatch.setattr(cli, "sync_forecast_runs", boom)
    assert cli.main([]) == code
    r = json.loads(capsys.readouterr().out)
    assert r["status"] == status and r["database_list"] == {"status": "failed", "reason": "RuntimeError"}
    assert json.loads(cli.SYNC_STATUS.read_text(encoding="utf-8"))["status"] == "failed"


@pytest.mark.parametrize("status, args", [("busy", []), ("published", ["--no-database"])])
def test_no_sync_while_another_refresh_runs_or_when_switched_off(cli, monkeypatch, status, args):
    monkeypatch.setattr(cli, "refresh", lambda screening: {"status": status})
    monkeypatch.setattr(cli, "sync_forecast_runs", lambda: pytest.fail("the database was asked"))
    cli.main(args)


def test_the_sync_starts_only_after_the_refresh_has_returned(cli, monkeypatch):
    order = []
    monkeypatch.setattr(cli, "refresh", lambda screening: order.append("refresh") or {"status": "published"})
    monkeypatch.setattr(cli, "sync_forecast_runs", lambda: order.append("database") or {"status": "updated"})
    cli.main([])
    assert order == ["refresh", "database"]


def test_a_server_that_is_off_is_reported_without_private_details():
    import psycopg

    def off(**kw):
        assert "password" not in kw and kw["connect_timeout"] <= 3
        raise psycopg.OperationalError('connection failed for user "secret_user"')
    assert P.sync_forecast_runs(connect=off) == {"status": "not_available", "reason": "no_connection"}


@pytest.fixture
def scratch():
    """The real database inside a transaction that is rolled back: the real list is never changed by a test."""
    import os

    import psycopg
    try:
        conn = psycopg.connect(host=os.environ.get("PGHOST", "localhost"), port=os.environ.get("PGPORT", "5432"), dbname=os.environ.get("PGDATABASE", "school_flood_risk"),
                               user="sfr_loader", connect_timeout=2)
        conn.execute("SELECT 1 FROM sfr.forecast_run LIMIT 1")
    except psycopg.Error as exc:
        pytest.skip(f"the database is not available here: {type(exc).__name__}")

    class Keep:                                     # `with conn` in the function must not end the outer transaction
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def __getattr__(self, name): return getattr(conn, name)
    yield conn, lambda **kw: Keep()
    conn.rollback()
    conn.close()


def ids(conn):
    return {r[0] for r in conn.execute("SELECT run_id FROM sfr.forecast_run")}


def test_live_missing_old_and_changed_runs_are_corrected(scratch):
    conn, connect = scratch
    want = set(P.forecast_runs().run_id)
    P.sync_forecast_runs(connect)
    assert ids(conn) == want and P.sync_forecast_runs(connect)["status"] == "unchanged"
    one, other = sorted(want)[:2]
    conn.execute("DELETE FROM sfr.forecast_run WHERE run_id = %s", (one,))
    conn.execute("UPDATE sfr.forecast_run SET forecast_day = '2020-01-01' WHERE run_id = %s", (other,))
    r = P.sync_forecast_runs(connect)
    assert r["status"] == "updated" and ids(conn) == want
    assert not conn.execute("SELECT 1 FROM sfr.forecast_run WHERE forecast_day = '2020-01-01'").fetchone()


def test_live_the_list_stays_when_no_bundle_can_be_read_or_the_copy_fails(scratch, monkeypatch):
    conn, connect = scratch
    P.sync_forecast_runs(connect)
    before, good = ids(conn), P.forecast_runs()
    monkeypatch.setattr(P, "forecast_runs", lambda: good.iloc[:0])
    assert P.sync_forecast_runs(connect)["reason"] == "no_published_run_found" and ids(conn) == before
    monkeypatch.setattr(P, "forecast_runs", lambda: good.assign(window_end_utc="not a time"))
    assert P.sync_forecast_runs(connect)["status"] == "failed" and ids(conn) == before
