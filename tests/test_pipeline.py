"""
End-to-end tests: pipeline, storage, reports and every page of the app.
They use a temporary database, never the real one.

Run with:
    python -m pytest tests/test_pipeline.py
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from backend.analysis_engine import run_analysis  # noqa: E402
from backend.fault_localization import localize_faults  # noqa: E402
from backend.root_cause import analyze_root_cause  # noqa: E402
from database import analysis_repository as repo  # noqa: E402
from database.db_connection import init_db  # noqa: E402

DIV = "def divide(a, b):\n    return a / b\n\nprint(divide(10, 0))\n"
COVERAGE = json.dumps({"total_failing": 2, "total_passing": 3, "statements": [
    {"line": 2, "statement": "return a / b", "ef": 2, "ep": 1},
    {"line": 4, "statement": "print(divide(10, 0))", "ef": 2, "ep": 3}]})


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    import database.db_connection as dbc
    monkeypatch.setattr(dbc, "DB_PATH", str(tmp_path / "test.db"))
    init_db()


def run(code=DIV, **kw):
    payload = {"code": code, "filename": "divide.py", "language": "Python",
               "options": {"fault_localization": True}}
    payload.update(kw)
    return run_analysis(payload)


def test_full_result_survives_storage():
    res = run(error_logs="ZeroDivisionError: division by zero", coverage_data=COVERAGE)
    assert res["status"] == "Bug Found" and res["bugs_detected"] == 1
    assert res["root_cause"]["top_category"] == "Arithmetic Error"
    assert res["evidence_fusion"]["available"]
    assert repo.insert_analysis(res)
    rec = repo.get_analysis_by_id(res["id"])
    for key in ("root_cause", "defect_prediction", "fault_localization", "explainability"):
        assert rec[key] == json.loads(json.dumps(res[key])), key
    assert len(rec["findings"]) == 1 and rec["fixes"][0]["disclaimer"]
    assert "analysis_id" not in rec["metrics"] and rec["metrics"]["defect_prob"] is not None


def test_root_cause_without_logs():
    rc = run()["root_cause"]
    assert rc["available"] and rc["basis"] == "static findings"
    assert "Line 2" in rc["evidence"]


@pytest.mark.parametrize("log,expected", [
    ("java.lang.NullPointerException at Main.java:4", "Null Reference"),
    ("IndexError: list index out of range", "Index / Boundary Error"),
    ("sqlite3.OperationalError: database is locked", "Database / I/O Failure"),
    ("ModuleNotFoundError: No module named 'x'", "Configuration Error"),
    ("java.lang.OutOfMemoryError: Java heap space", "Resource Exhaustion"),
    ("Segmentation fault (core dumped)", "Memory Error"),
])
def test_root_cause_from_logs(log, expected):
    assert analyze_root_cause([], log)["top_category"] == expected


def test_root_cause_is_not_invented():
    assert not analyze_root_cause([], "")["available"]
    assert not run("x = 1\nprint(x)\n")["root_cause"]["available"]


def test_old_records_still_open():
    """Records saved before detail_json existed have no stored root cause."""
    res = run()
    repo.insert_analysis(res)
    conn = repo.get_connection()
    conn.execute("UPDATE analyses SET detail_json=NULL")
    conn.commit()
    conn.close()
    rec = repo.get_analysis_by_id(res["id"])
    assert rec["root_cause"]["top_category"] == "Arithmetic Error"


def test_same_second_runs_do_not_overwrite():
    ids = {run()["id"] for _ in range(3)}
    assert len(ids) == 3


@pytest.mark.parametrize("code", ["", "   \n", "x" * 60_000, "\x00\x01\x02\x03"],
                         ids=["empty", "blank", "too-long", "binary"])
def test_invalid_input_is_blocked(code):
    assert run(code)["status"] == "Validation Failed"


def test_line_endings_and_bom():
    res = run("﻿" + DIV.replace("\n", "\r\n"))
    assert [f["line_number"] for f in res["findings"]] == [2]


@pytest.mark.parametrize("bad", ["[]", "{", "null", '{"total_failing":"x","statements":[1]}',
                                 '{"total_failing":1,"statements":["a"]}',
                                 '{"total_failing":1,"statements":[{"ef":5}]}', '{"total_failing":0,"statements":[{}]}'])
def test_bad_coverage_is_rejected(bad):
    assert not localize_faults(bad)["available"]
    run(coverage_data=bad)      # must not raise


def test_filters_and_stats():
    repo.insert_analysis(run())
    repo.insert_analysis(run("x = 1\nprint(x)\n", filename="50%_off.py"))
    assert len(repo.get_all_analyses({"filename": "%"})) == 1
    assert len(repo.get_all_analyses({"status": "No Bugs"})) == 1
    for days in (None, 1, 7, 30, 90):
        s = repo.get_dashboard_stats(days)
        assert (s["total_analyses"], s["bugs_detected"], s["clean_programs"]) == (2, 1, 1)
        assert s["fixes_suggested"] >= 1 and s["bug_type_distribution"]


def test_reports():
    from reports.csv_generator import generate_csv
    from reports.json_generator import generate_json
    from reports.pdf_generator import generate_pdf
    res = run("# é 漢 — “x”\n" + DIV, filename="=漢字.py", coverage_data=COVERAGE)
    repo.insert_analysis(res)
    for rec in (res, repo.get_analysis_by_id(res["id"])):
        assert generate_pdf(rec)[:4] == b"%PDF"
        assert json.loads(generate_json(rec))["root_cause"]["available"]
        text = generate_csv(rec)
        assert "Root Cause" in text and "'=漢字.py" in text


@pytest.mark.parametrize("lang,code,must_compile", [
    ("Python", DIV, True),
    ("Python", "a=1\nb=0\nc = a // b\nprint(c)\n", True),
    ("Python", "def f(a=[]):\n    return a\nprint(f())\n", True),
    ("Python", "x=1\nif x>0\n    print(x)\n", True),
])
def test_fixes_are_valid_python(lang, code, must_compile):
    res = run(code)
    fx = [f for f in res["fixes"] if f["fixed_code"]][0]
    lines = code.splitlines()
    lines[fx["line_number"] - 1] = fx["fixed_code"]
    compile("\n".join(lines), "fixed.py", "exec")


# ── User interface ────────────────────────────────────────────────────────────

@pytest.fixture
def app(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(os.path.join(ROOT, "app.py"), default_timeout=120).run()


def go(app, page):
    app.button(key=f"nav_{page}").click().run()
    assert not app.exception, [e.value for e in app.exception]
    return app


def analyze(app, code, language="Python"):
    go(app, "Analyze Code")
    app.button(key=f"lang_btn_{language}").click().run()
    app.text_area(key="ac_code_widget_0").set_value(code)
    app.button(key="ac_run").click().run()
    assert not app.exception, [e.value for e in app.exception]
    return app


def html(app):
    return "\n".join(m.value for m in app.markdown)


def test_every_page_opens_empty(app):
    for page in ("Home", "Analyze Code", "Dashboard", "History", "Reports", "About Project"):
        go(app, page)


def test_analyze_then_report_history_dashboard(app):
    analyze(app, DIV)
    assert "Bug Found" in html(app) and "Arithmetic Error" in html(app)
    app.button(key="ac_view_full").click().run()
    assert not app.exception and "Arithmetic Error" in html(app)
    rid = repo.get_all_analyses()[0]["id"]
    go(app, "History")
    app.button(key=f"view_{rid}").click().run()
    assert not app.exception and "Division by zero" in html(app)
    app.button(key=f"ren_{rid}").click().run()
    app.text_input(key=f"new_name_{rid}").set_value("renamed.py")
    app.button(key=f"save_ren_{rid}").click().run()
    assert repo.get_all_analyses()[0]["filename"] == "renamed.py"
    go(app, "Dashboard")
    go(app, "History")
    app.button(key=f"del_{rid}").click().run()
    app.button(key=f"yes_{rid}").click().run()
    assert not app.exception and repo.get_all_analyses() == []


def test_submitted_markup_is_escaped(app):
    analyze(app, "print('<img src=x onerror=alert(1)>')\nprint(undefined_name)\n")
    go(app, "Reports")
    assert "<img src=x" not in html(app)


def test_reports_lists_identically_named_runs(app):
    for _ in range(3):
        repo.insert_analysis(run())
    go(app, "Reports")
    assert len(app.selectbox(key="report_select").options) == 3


def test_clear_resets_everything(app):
    analyze(app, DIV)
    app.text_area(key="ac_err_widget_0").set_value("boom").run()
    app.button(key="ac_clear").click().run()
    assert all(t.value == "" for t in app.text_area)


def test_empty_code_shows_error(app):
    go(app, "Analyze Code")
    app.button(key="ac_run").click().run()
    assert not app.exception and app.error
