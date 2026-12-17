"""PostGIS selection of schools (mcp_server/vector_store.py, src/postgis_load.py, scripts/create_database.py).

Part 1 needs no database: a simulated connection tests the failures, the fallback and the safety checks.
Part 2 (class names starting with Live) compares the real database with the files. It is skipped, not failed, on a
computer without the database; `pytest -rs` shows the reason.
"""
import json
import subprocess
import types

import numpy as np
import pytest
import shapely
from shapely.geometry import Point, box

from mcp_server import areas as A
from mcp_server import data, vector_store as V
from mcp_server.tools.school_tools import aggregate, schools_in_area
from mcp_server.tools.schools_near import schools_near
from scripts.create_database import merge_pgpass
from src import config, postgis_load as P
from src.model_cache import client_env

pytestmark = pytest.mark.skipif(not (config.SCHOOLS_PRIMARY_PATH.exists() and config.GAZETTEER_PATH.exists()), reason="project data not on this machine")
BALATA = {"place_id": "pcbs:11150960"}
NABLUS = {"type": "governorate", "name": "نابلس"}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for k in ("SFR_VECTOR_BACKEND", "SFR_VECTOR_FALLBACK"):
        monkeypatch.delenv(k, raising=False)
    V.POSTGIS.close()
    V.POSTGIS.failed_until = 0.0
    yield
    V.POSTGIS.close()
    V.POSTGIS.failed_until = 0.0


def selection(r):
    return (r.get("technical") or r["error"]["details"])["school_selection"]


def without_store(r):
    r = json.loads(json.dumps(r))
    r["technical"].pop("school_selection")
    return r


# ------------------------------------------------------------------------------------------------ part 1: no database
class FakeConnection:
    """Answers the readiness question; other queries come from `answer` (an exception is raised)."""

    def __init__(self, ready=None, answer=()):
        self.ready = ready or (P.fingerprint(config.SCHOOLS_PRIMARY_PATH), P.fingerprint(config.BOUNDARIES_ADM2_PATH), False, 323)
        self.answer, self.closed, self.sql = list(answer), False, []

    def execute(self, sql, params=None):
        self.sql.append(sql)
        rows = [self.ready] if sql == V.SQL_READY else self.answer.pop(0)
        if isinstance(rows, Exception):
            raise rows
        return types.SimpleNamespace(fetchone=lambda: rows[0], fetchall=lambda: rows)

    def close(self):
        self.closed = True


@pytest.fixture
def postgis(monkeypatch):
    """Use PostGIS with the given simulated connections (an exception = the server does not answer)."""
    def start(*connections):
        import psycopg
        todo, made = list(connections), []

        def connect(**kw):
            made.append(kw)
            c = todo.pop(0)
            if isinstance(c, Exception):
                raise c
            return c
        monkeypatch.setattr(psycopg, "connect", connect)
        monkeypatch.setenv("SFR_VECTOR_BACKEND", "postgis")
        return made
    return start


def test_files_are_the_default_and_the_answer_says_so():
    r = schools_near(BALATA, 800, rain_mode="none")
    assert selection(r) == {"requested": "files", "used": "files", "predicate": None, "fallback_reason": None}
    assert r["simple"]["group"]["schools_found"] == 11 and V.FALLBACK_WARNING not in r["warnings"]


def test_a_database_answer_is_used_and_named(postgis):
    made = postgis(FakeConnection(answer=[[("NBL-1145", 12.34), ("NBL-1001", 99.0)]]))
    r = schools_near(BALATA, 800, rain_mode="none")
    assert [s["school_id"] for s in r["simple"]["schools"]] == ["NBL-1145", "NBL-1001"] and r["simple"]["schools"][0]["distance_m"] == 12.3
    assert selection(r)["used"] == "postgis" and "ST_DWithin" in selection(r)["predicate"] and V.FALLBACK_WARNING not in r["warnings"]
    assert "password" not in made[0] and "default_transaction_read_only=on" in made[0]["options"] and made[0]["connect_timeout"] <= 2


def test_stopped_server_gives_the_same_schools_from_the_files_and_never_claims_postgis(postgis):
    import psycopg
    expected = {t.__name__: t(*a, rain_mode="none") for t, a in ((schools_near, (BALATA, 800)), (schools_in_area, (NABLUS,)), (aggregate, ("fhi_class", NABLUS)))}
    postgis(psycopg.OperationalError("connection to server at \"localhost\", user \"secret_user\" failed"))
    for t, a in ((schools_near, (BALATA, 800)), (schools_in_area, (NABLUS,)), (aggregate, ("fhi_class", NABLUS))):
        r = t(*a, rain_mode="none")
        assert selection(r) == {"requested": "postgis", "used": "files", "predicate": None, "fallback_reason": "no_connection"}
        assert V.FALLBACK_WARNING in r["warnings"] and "secret_user" not in json.dumps(r, ensure_ascii=False)
        same, r = without_store(expected[t.__name__]), without_store(r)
        r["warnings"].remove(V.FALLBACK_WARNING)
        assert r == same


def test_no_result_also_says_which_store_was_used(postgis):
    postgis(FakeConnection(answer=[[]]))
    r = schools_near({"lat": 31.9, "lon": 35.2}, 500, rain_mode="none")
    assert r["error"]["code"] == "no_results" and selection(r)["used"] == "postgis"


def test_without_fallback_the_tool_reports_missing_data(postgis, monkeypatch):
    import psycopg
    from mcp_server import server
    postgis(psycopg.OperationalError("x"))
    monkeypatch.setenv("SFR_VECTOR_FALLBACK", "none")
    with pytest.raises(data.DataUnavailable, match="no_connection"):
        schools_near(BALATA, 800, rain_mode="none")
    assert server  # the server turns DataUnavailable into the error code data_unavailable (tests/test_mcp_server.py)


@pytest.mark.parametrize("change, reason", [
    (lambda r: (r[0], r[1], True, r[3]), "role_is_not_read_only"),
    (lambda r: ("0" * 64, *r[1:]), "database_copy_is_out_of_date"),
    (lambda r: (*r[:3], 322), "database_copy_is_out_of_date"),
    (lambda r: (None, None, False, 323), "database_copy_is_out_of_date"),
])
def test_an_unsafe_role_or_an_old_copy_is_refused(postgis, change, reason):
    c = FakeConnection(ready=change(FakeConnection().ready))
    postgis(c)
    r = schools_near(BALATA, 800, rain_mode="none")
    assert selection(r)["fallback_reason"] == reason and selection(r)["used"] == "files" and c.closed


def test_missing_schema_is_a_fallback_too(postgis):
    import psycopg
    c = FakeConnection()
    c.execute = lambda *a: (_ for _ in ()).throw(psycopg.errors.UndefinedTable("sfr.school"))
    postgis(c)
    assert selection(schools_near(BALATA, 800, rain_mode="none"))["fallback_reason"] == "schema_missing"


def test_failed_database_is_not_asked_again_at_once_but_is_asked_later(postgis):
    import psycopg
    made = postgis(psycopg.OperationalError("x"), FakeConnection(answer=[[("NBL-1145", 1.0)]]))
    for _ in range(3):
        assert selection(schools_near(BALATA, 800, rain_mode="none"))["used"] == "files"
    assert len(made) == 1
    V.POSTGIS.failed_until = 0.0
    assert selection(schools_near(BALATA, 800, rain_mode="none"))["used"] == "postgis" and len(made) == 2


def test_a_cut_connection_is_renewed_once(postgis):
    import psycopg
    made = postgis(FakeConnection(answer=[[("NBL-1145", 1.0)], psycopg.OperationalError("cut")]), FakeConnection(answer=[[("NBL-1001", 2.0)]]))
    assert schools_near(BALATA, 800, rain_mode="none")["simple"]["schools"][0]["school_id"] == "NBL-1145"
    r = schools_near(BALATA, 800, rain_mode="none")
    assert r["simple"]["schools"][0]["school_id"] == "NBL-1001" and selection(r)["used"] == "postgis" and len(made) == 2


def test_wrong_settings_are_an_error_not_a_guess(monkeypatch):
    monkeypatch.setenv("SFR_VECTOR_BACKEND", "oracle")
    with pytest.raises(data.DataUnavailable):
        schools_near(BALATA, 800, rain_mode="none")


def test_settings_reach_the_server_but_a_password_never_does():
    env = client_env(environ={"SFR_MODEL_CACHE": "x", "SFR_VECTOR_BACKEND": "postgis", "PGUSER": "sfr_reader", "PGPASSWORD": "p"})
    assert env["SFR_VECTOR_BACKEND"] == "postgis" and env["PGUSER"] == "sfr_reader" and "PGPASSWORD" not in env


def test_a_school_exactly_on_the_circle_belongs_to_it():
    s = data.schools()
    x, y = s.geometry.x[0], s.geometry.y[0]
    d = float(np.hypot(s.geometry.x[7] - x, s.geometry.y[7] - y))
    assert s.school_id[7] in set(s.school_id[V.schools_within(x, y, d)[0]]) and s.school_id[7] not in set(s.school_id[V.schools_within(x, y, d - 0.001)[0]])


def test_a_school_on_the_edge_of_a_polygon_belongs_to_it():
    p = data.schools().geometry[0]
    assert 0 in V.schools_covered(box(p.x, p.y - 50, p.x + 100, p.y + 50))[0]


def test_the_import_finds_broken_references_before_writing():
    t = P.frames()
    assert P.problems(t) == [] and len(t["indicator_value"]) == 0                     # PCBS values wait for Basmala's agreement
    assert {k: len(t[k]) for k in ("governorate", "locality", "school", "school_locality", "place")} == {
        "governorate": 17, "locality": 613, "school": 323, "school_locality": 323, "place": 4079}
    assert all(v is None or isinstance(v, str) for v in t["governorate"].pcbs_code)   # no NaN that would become a text 'NaN'
    bad = {k: v.copy() for k, v in t.items()}
    bad["school_locality"].loc[0, "loc_code"] = "99999999"
    bad["school"] = bad["school"].iloc[[0, *range(len(bad["school"]))]]
    found = " ".join(P.problems(bad))
    assert "99999999" in found and "school: 1 duplicated keys" in found


def test_the_schema_gives_the_reader_only_select():
    grants = [x.strip() for x in P.SCHEMA_SQL.read_text(encoding="utf-8").splitlines() if x.startswith(("GRANT", "REVOKE"))]
    assert grants == ["GRANT USAGE ON SCHEMA sfr TO sfr_reader;", "GRANT SELECT ON ALL TABLES IN SCHEMA sfr TO sfr_reader;"]


def test_password_file_keeps_other_entries():
    old = "other:5432:db:me:keep\nlocalhost:5432:school_flood_risk:sfr_reader:old\n"
    new = merge_pgpass(old, {("localhost", "5432", "school_flood_risk", "sfr_reader"): "new"})
    assert new.splitlines() == ["localhost:5432:school_flood_risk:sfr_reader:new", "other:5432:db:me:keep"]


def test_no_password_file_is_in_the_project():
    names = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=config.ROOT, capture_output=True, text=True, encoding="utf-8").stdout.splitlines()
    assert not [n for n in names if n.lower().endswith((".env", "pgpass.conf", ".pgpass"))]


# ------------------------------------------------------------------------------------------------ part 2: the real database
def _live():
    try:
        conn = V._PostGIS()._connect()
    except V.StoreUnavailable as exc:
        return None, exc.reason
    return conn, ""


@pytest.fixture(scope="module")
def db():
    conn, why = _live()
    if conn is None:
        pytest.skip(f"the PostGIS database is not available here: {why}")
    yield conn
    conn.close()


@pytest.fixture
def both(db, monkeypatch):
    """Run the same call with both stores; the database must really have been used."""
    def run(f, *args):
        monkeypatch.setenv("SFR_VECTOR_BACKEND", "files")
        a = f(*args)
        monkeypatch.setenv("SFR_VECTOR_BACKEND", "postgis")
        b = f(*args)
        assert b[-1]["used"] == "postgis"
        return a, b
    return run


class TestLive:
    def test_every_school_as_centre_at_five_distances(self, both):
        s = data.schools()
        for x, y in zip(s.geometry.x, s.geometry.y):
            for r in (250, 500, 800, 1000, 5000):
                (i, d, _), (j, e, _) = both(V.schools_within, x, y, r)
                assert (i == j).all() and np.allclose(d, e, rtol=0, atol=1e-6)

    def test_radius_exactly_equal_to_a_distance(self, both):
        s = data.schools()
        x, y = s.geometry.x[0], s.geometry.y[0]
        for d in np.hypot(s.geometry.x - x, s.geometry.y - y):
            (i, _, _), (j, _, _) = both(V.schools_within, x, y, float(d))
            assert (i == j).all()

    def test_every_governorate_and_locality(self, both, db):
        for r in data.governorates().itertuples():
            (i, _), (j, _) = both(V.schools_covered, r.geometry, r.adm2_pcode)
            assert (i == j).all() and len(j) == (323 if r.adm2_pcode == config.NABLUS_ADM2_PCODE else 0)
        import geopandas as gpd
        for g in gpd.read_file(config.PCBS_LOCALITIES_PATH, layer="localities").query("gov_code == '1115'").geometry:
            (i, _), (j, _) = both(V.schools_covered, g)
            assert (i == j).all()

    def test_drawn_polygons_with_schools_on_their_edges(self, both):
        s = data.schools().geometry
        rng = np.random.default_rng(1)
        for _ in range(100):
            a, b, c = rng.choice(len(s), 3, replace=False)
            g = shapely.convex_hull(shapely.MultiPoint([s[a], s[b], s[c]]))
            if g.geom_type == "Polygon":
                (i, _), (j, _) = both(V.schools_covered, g)
                assert (i == j).all() and {a, b, c} <= set(j)

    @pytest.mark.parametrize("f, args", [(schools_near, (BALATA, 800, "scenario", 80)), (schools_near, ({"lat": 32.2211, "lon": 35.2544}, 2000, "none")),
                                         (schools_in_area, (NABLUS, "scenario", 80)), (aggregate, ("fhi_class", NABLUS, "none")), (aggregate, ("locality", NABLUS, "none"))])
    def test_whole_answers_are_identical(self, db, monkeypatch, f, args):
        a = f(*args)
        monkeypatch.setenv("SFR_VECTOR_BACKEND", "postgis")
        b = f(*args)
        assert selection(b)["used"] == "postgis"
        for r in (a, b):
            for t in r["technical"].get("schools") or []:
                if t.get("distance_m") is not None:
                    t["distance_m"] = round(t["distance_m"], 6)
        assert without_store(a) == without_store(b)

    def test_the_reader_cannot_change_anything(self, db):
        import psycopg
        for q in ("INSERT INTO sfr.indicator VALUES ('x','x','x','x')", "UPDATE sfr.school SET name_en = 'x'", "DELETE FROM sfr.place",
                  "TRUNCATE sfr.forecast_run", "DROP TABLE sfr.school", "CREATE TABLE sfr.t (a int)", "CREATE TABLE public.t (a int)"):
            for prepare in ("SET default_transaction_read_only = off", "SET default_transaction_read_only = on"):        # rights, not only the setting
                db.execute(prepare)
                with pytest.raises(psycopg.Error) as e, db.transaction(force_rollback=True):
                    db.execute(q)
                assert e.value.sqlstate in ("42501", "25006")
        rights = db.execute("SELECT rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname = current_user").fetchone()
        assert rights == (False, False, False)

    def test_spatial_index_is_usable_for_4000_places(self, db):
        plan = "\n".join(r[0] for r in db.execute(
            "EXPLAIN SELECT count(*) FROM sfr.place WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint(176508.6, 171829.3), 28191), 2000)").fetchall())
        assert "place_geom_gist" in plan

    def test_every_demonstration_query_works(self, db):
        import re
        parts = re.split(r"\n(?=-- \d+\. )", (config.ROOT / "db" / "demo_queries.sql").read_text(encoding="utf-8"))[1:]
        n = {int(re.match(r"-- (\d+)", q).group(1)): len(db.execute(q).fetchall()) for q in parts}
        assert len(n) == 12 and all(n.values()) and (n[2], n[3], n[6], n[10], n[12]) == (11, 1, 4, 6, 1)

    def test_a_server_that_cannot_be_reached_is_a_named_fallback(self, db, monkeypatch):
        monkeypatch.setenv("SFR_VECTOR_BACKEND", "postgis")
        monkeypatch.setenv("PGPORT", "5999")
        r = schools_near(BALATA, 800, rain_mode="none")
        assert selection(r) == {"requested": "postgis", "used": "files", "predicate": None, "fallback_reason": "no_connection"}

    def test_places_without_location_stay_unknown(self, db):
        n, blank = db.execute("SELECT count(*) FILTER (WHERE geom IS NULL AND kind = 'locality'), count(*) FILTER (WHERE ST_X(geom) = 0) FROM sfr.place").fetchone()
        assert (n, blank) == (6, 0)
