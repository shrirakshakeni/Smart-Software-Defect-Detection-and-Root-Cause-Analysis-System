"""
Smoke test - run with:
    python tests/smoke_test.py
"""
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

# Throw-away database and models: never touch the real ones.
import tempfile
_TMP = tempfile.mkdtemp(prefix="bugdetector_test_")
os.environ["BUGDETECTOR_DB"] = os.path.join(_TMP, "test.db")
os.environ["BUGDETECTOR_MODELS"] = os.path.join(_TMP, "models")

errors = []
passed = []


def chk(label, fn):
    try:
        result = fn()
        passed.append(f"  PASS  {label}" + (f"  ->  {result}" if result else ""))
    except Exception as e:
        errors.append(f"  FAIL  {label}  ->  {e}")


# ── 1. Config ──────────────────────────────────────────────────────────────────
def _config():
    from config import APP_NAME, SUPPORTED_LANGUAGES
    return f"{APP_NAME}, languages={SUPPORTED_LANGUAGES}"
chk("config", _config)

# ── 2. Database init ───────────────────────────────────────────────────────────
def _db():
    from database.db_connection import init_db
    init_db()
    return "DB tables created/verified"
chk("database init", _db)

# ── 3. ML training ─────────────────────────────────────────────────────────────
def _ml():
    from ml.model_training import train_all
    train_all(force=True)
    return "models trained"
chk("ML model training", _ml)

# ── 4. Model loading ───────────────────────────────────────────────────────────
def _load():
    from ml.model_loader import get_defect_model, get_log_classifier, get_tfidf_vectorizer
    assert get_defect_model()   is not None, "defect model None"
    assert get_log_classifier() is not None, "log classifier None"
    assert get_tfidf_vectorizer() is not None, "tfidf None"
    return "all 3 models loaded"
chk("model loading", _load)

# ── 5. Python analyzer ────────────────────────────────────────────────────────
def _py_analyzer():
    from analyzers.python_analyzer import analyze
    code = "num1=10\nnum2=0\nresult = num1 / num2\nprint(result)"
    r = analyze(code, "test.py")
    n = len(r["findings"])
    assert r["bugs_found"] == 1, r["findings"]
    return f"{n} finding(s), bugs_found={r['bugs_found']}"
chk("Python analyzer", _py_analyzer)

# ── 6. Java analyzer ──────────────────────────────────────────────────────────
def _java_analyzer():
    from analyzers.java_analyzer import analyze
    code = 'public class Test {\n  public static void main(String[] a) {\n    String s = null;\n    if (s == "hello") System.out.println(s);\n  }\n}'
    r = analyze(code, "Test.java")
    return f"{len(r['findings'])} finding(s)"
chk("Java analyzer", _java_analyzer)

# ── 7. JavaScript analyzer ────────────────────────────────────────────────────
def _js_analyzer():
    from analyzers.javascript_analyzer import analyze
    code = "var x = 1;\nif (x == '1') {\n  console.log('equal');\n}"
    r = analyze(code, "test.js")
    return f"{len(r['findings'])} finding(s)"
chk("JavaScript analyzer", _js_analyzer)

# ── 8. C analyzer ─────────────────────────────────────────────────────────────
def _c_analyzer():
    from analyzers.c_analyzer import analyze
    code = '#include<stdio.h>\nint main(){\n  char buf[10];\n  gets(buf);\n  return 0;\n}'
    r = analyze(code, "test.c")
    return f"{len(r['findings'])} finding(s)"
chk("C analyzer", _c_analyzer)

# ── 9. Defect prediction ──────────────────────────────────────────────────────
def _defect_pred():
    from ml.defect_prediction import predict_defect
    metrics = {"loc": 120, "cyclomatic": 8, "nesting_depth": 3, "fan_out": 5}
    r = predict_defect(metrics)
    assert r["available"], r.get("reason")
    return f"prob={r['defect_probability']} label={r['label']}"
chk("defect prediction", _defect_pred)

# ── 10. Log classifier ────────────────────────────────────────────────────────
def _log_clf():
    from ml.log_classifier import classify_log
    r = classify_log("NullPointerException at line 42: object reference not set")
    assert r["available"], r.get("reason")
    return f"top={r['top_category']} prob={r['top_probability']}"
chk("log classifier", _log_clf)

# ── 11. Fault localisation ────────────────────────────────────────────────────
def _fl():
    from backend.fault_localization import localize_faults
    import json
    cov = json.dumps({
        "total_failing": 3, "total_passing": 7,
        "statements": [
            {"line": 6, "statement": "result = a/b", "ef": 3, "ep": 1},
            {"line": 2, "statement": "return a/b",   "ef": 3, "ep": 2},
        ]
    })
    r = localize_faults(cov)
    assert r["available"]
    return f"top line={r['top_suspicious']['line_number']} ochiai={r['top_suspicious']['ochiai_score']}"
chk("fault localisation (Ochiai)", _fl)

# ── 12. Full pipeline ─────────────────────────────────────────────────────────
def _pipeline():
    from backend.analysis_engine import run_analysis
    code = "def divide(a,b):\n    return a/b\nnum1=10\nnum2=0\nresult=divide(num1,num2)\nprint(result)"
    res = run_analysis({
        "code": code, "filename": "divide.py", "language": "Python",
        "options": {
            "detect_bugs": True, "root_cause": True,
            "fault_localization": False, "explainable_ai": True, "suggest_fixes": True,
        },
    })
    assert res["bugs_detected"] == 1 and res["root_cause"]["available"]
    return (f"lang={res['language']} bugs={res['bugs_detected']} "
            f"status={res['status']} fixes={len(res['fixes'])}")
chk("full analysis pipeline", _pipeline)

# ── 13. DB persistence ────────────────────────────────────────────────────────
def _db_persist():
    from backend.analysis_engine import run_analysis
    from database.analysis_repository import insert_analysis, get_analysis_by_id
    code = "x = None\nprint(x.value)"
    res  = run_analysis({
        "code": code, "filename": "null_test.py", "language": "Python",
        "options": {"detect_bugs": True, "root_cause": False,
                    "fault_localization": False, "explainable_ai": False, "suggest_fixes": False},
    })
    ok = insert_analysis(res)
    assert ok, "insert failed"
    fetched = get_analysis_by_id(res["id"])
    assert fetched is not None, "fetch returned None"
    return f"saved and retrieved id={res['id']}"
chk("DB persistence round-trip", _db_persist)

# ── 14. Reports ───────────────────────────────────────────────────────────────
def _reports():
    from database.analysis_repository import get_all_analyses
    recs = get_all_analyses()
    if not recs:
        return "no records to test"
    rec = recs[0]
    from reports.json_generator import generate_json
    from reports.csv_generator import generate_csv
    j = generate_json(rec)
    c = generate_csv(rec)
    assert len(j) > 10 and len(c) > 10
    # PDF
    from reports.pdf_generator import generate_pdf
    pdf = generate_pdf(rec)
    assert len(pdf) > 100
    return f"JSON={len(j)}b CSV={len(c)}b PDF={len(pdf)}b"
chk("report generation (JSON/CSV/PDF)", _reports)

# ── 15. Dashboard stats ───────────────────────────────────────────────────────
def _dash():
    from database.analysis_repository import get_dashboard_stats
    s = get_dashboard_stats()
    return (f"total={s['total_analyses']} bugs={s['bugs_detected']} "
            f"clean={s['clean_programs']}")
chk("dashboard stats", _dash)

# ── Summary ────────────────────────────────────────────────────────────────────
print("=" * 60)
print("  BugDetector AI -- Smoke Test Results")
print("=" * 60)
for p in passed:
    print(p.encode("ascii", "replace").decode())
if errors:
    print("\nFAILED:")
    for e in errors:
        print(e.encode("ascii", "replace").decode())
    sys.exit(1)
else:
    print(f"\nAll {len(passed)} checks passed.")
