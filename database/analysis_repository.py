# database/analysis_repository.py - All DB read/write operations

import json
import os
import re
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from database.db_connection import get_connection


# Result parts without their own table; stored together as JSON.
_DETAIL_KEYS = (
    "root_cause", "defect_prediction", "explainability", "fault_localization",
    "evidence_fusion", "svm_prediction", "nb_prediction", "xgboost_prediction",
    "similarity_matches", "kmeans_cluster", "nlp_preprocessing",
    "validation_warnings", "pipeline_notes",
)


def _number(value):
    """Numeric metric value, or None for 'N/A ...' placeholders."""
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


# ── Insert ─────────────────────────────────────────────────────────────────────

def insert_analysis(record: dict) -> bool:
    """Insert a complete analysis record and all sub-records."""
    conn = get_connection()
    try:
        cur = conn.cursor()

        # Main analyses row
        cur.execute("""
            INSERT OR REPLACE INTO analyses
            (id, filename, language, code_text, status, bugs_detected,
             analysis_date, error_logs, stack_trace, app_logs, coverage_data, detail_json)
            VALUES (:id, :filename, :language, :code_text, :status, :bugs_detected,
                    :analysis_date, :error_logs, :stack_trace, :app_logs, :coverage_data,
                    :detail_json)
        """, {
            "id":            record.get("id"),
            "filename":      record.get("filename") or "unknown",
            "language":      record.get("language") or "Unknown",
            "code_text":     record.get("code_text", ""),
            "status":        record.get("status", "Completed"),
            "bugs_detected": record.get("bugs_detected", 0),
            "analysis_date": record.get("analysis_date", datetime.now().isoformat()),
            "error_logs":    record.get("error_logs", ""),
            "stack_trace":   record.get("stack_trace", ""),
            "app_logs":      record.get("app_logs", ""),
            "coverage_data": record.get("coverage_data", ""),
            "detail_json":   json.dumps(
                {k: record[k] for k in _DETAIL_KEYS if record.get(k)}, default=str),
        })

        aid = record["id"]

        # Diagnostic findings
        for f in record.get("findings", []):
            cur.execute("""
                INSERT INTO diagnostic_findings
                (analysis_id, bug_type, severity, line_number, message, description, source)
                VALUES (?,?,?,?,?,?,?)
            """, (aid, f.get("bug_type"), f.get("severity"), f.get("line_number"),
                  f.get("message"), f.get("description"), f.get("source", "static")))

        # Root-cause predictions
        for rc in record.get("root_causes", []):
            cur.execute("""
                INSERT INTO root_cause_predictions
                (analysis_id, category, probability, rank, evidence)
                VALUES (?,?,?,?,?)
            """, (aid, rc.get("category"), rc.get("probability"),
                  rc.get("rank"), rc.get("evidence")))

        # Module metrics
        m = record.get("metrics")
        if m:
            cur.execute("""
                INSERT INTO module_metrics
                (analysis_id, loc, cyclomatic, halstead_volume, nesting_depth,
                 fan_out, code_churn, num_authors, past_defects, test_coverage, defect_prob)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """, (aid, *(_number(m.get(k)) for k in (
                "loc", "cyclomatic", "halstead_volume", "nesting_depth", "fan_out",
                "code_churn", "num_authors", "past_defects", "test_coverage", "defect_prob"))))

        # Coverage results
        for cv in record.get("coverage_results", []):
            cur.execute("""
                INSERT INTO coverage_results
                (analysis_id, statement, line_number, ochiai_score, ef, ep, total_failing, rank)
                VALUES (?,?,?,?,?,?,?,?)
            """, (aid, cv.get("statement"), cv.get("line_number"), cv.get("ochiai_score"),
                  cv.get("ef"), cv.get("ep"), cv.get("total_failing"), cv.get("rank")))

        # Suggested fixes
        for fx in record.get("fixes", []):
            cur.execute("""
                INSERT INTO suggested_fixes
                (analysis_id, original_code, fixed_code, explanation, line_number, fix_type)
                VALUES (?,?,?,?,?,?)
            """, (aid, fx.get("original_code"), fx.get("fixed_code"),
                  fx.get("explanation"), fx.get("line_number"), fx.get("fix_type")))

        conn.commit()
        return True
    except Exception as e:
        conn.rollback()
        from utils.logger import get_logger
        get_logger().error(f"insert_analysis failed: {e}")
        return False
    finally:
        conn.close()


# ── Retrieve ───────────────────────────────────────────────────────────────────

def get_analysis_by_id(analysis_id: str) -> dict | None:
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM analyses WHERE id=?", (analysis_id,))
        row = cur.fetchone()
        if not row:
            return None
        record = dict(row)

        cur.execute("SELECT * FROM diagnostic_findings WHERE analysis_id=?", (analysis_id,))
        record["findings"] = [dict(r) for r in cur.fetchall()]

        cur.execute("SELECT * FROM root_cause_predictions WHERE analysis_id=? ORDER BY rank", (analysis_id,))
        record["root_causes"] = [dict(r) for r in cur.fetchall()]

        cur.execute("SELECT * FROM module_metrics WHERE analysis_id=?", (analysis_id,))
        m = cur.fetchone()
        record["metrics"] = {
            k: v for k, v in dict(m).items()
            if k not in ("id", "analysis_id") and v is not None
        } if m else {}

        cur.execute("SELECT * FROM coverage_results WHERE analysis_id=? ORDER BY rank", (analysis_id,))
        record["coverage_results"] = [dict(r) for r in cur.fetchall()]

        cur.execute("SELECT * FROM suggested_fixes WHERE analysis_id=?", (analysis_id,))
        record["fixes"] = [dict(r) for r in cur.fetchall()]

        try:
            record.update(json.loads(record.pop("detail_json", None) or "{}"))
        except ValueError:
            pass
        _fill_missing_details(record)
        return record
    finally:
        conn.close()


def _fill_missing_details(record: dict) -> None:
    """Rebuild what older records (saved before detail_json) can still provide."""
    if not record.get("root_cause"):
        top3 = [{k: r[k] for k in ("category", "probability", "rank", "evidence")}
                for r in record["root_causes"]]
        if top3:
            record["root_cause"] = {
                "available": True, "basis": "saved prediction",
                "top_category": top3[0]["category"],
                "top_probability": top3[0]["probability"] or 0, "top3": top3,
            }
        else:
            from backend.root_cause import analyze_root_cause
            logs = "\n".join(filter(None, (record.get(k) for k in
                                           ("error_logs", "stack_trace", "app_logs"))))
            record["root_cause"] = analyze_root_cause(record["findings"], logs)
    if not record.get("fault_localization") and record["coverage_results"]:
        record["fault_localization"] = {
            "available": True, "ranked_statements": record["coverage_results"],
            "top_suspicious": record["coverage_results"][0],
        }
    if record["fixes"]:
        from backend.recommendation_engine import DISCLAIMER
        for fx in record["fixes"]:
            fx.setdefault("disclaimer", DISCLAIMER)


def attach_bug_types(records: list[dict]) -> list[dict]:
    """Add a minimal 'findings' list (bug types only) to each record."""
    if not records:
        return records
    conn = get_connection()
    try:
        by_id: dict[str, list] = {}
        for r in conn.execute("SELECT analysis_id, bug_type FROM diagnostic_findings"):
            by_id.setdefault(r["analysis_id"], []).append({"bug_type": r["bug_type"]})
    finally:
        conn.close()
    for rec in records:
        rec["findings"] = by_id.get(rec["id"], [])
    return records


def get_statuses() -> list[str]:
    """Distinct statuses actually present, for the History filter."""
    conn = get_connection()
    try:
        return [r[0] for r in conn.execute("SELECT DISTINCT status FROM analyses ORDER BY status")]
    finally:
        conn.close()


def get_all_analyses(filters: dict | None = None) -> list[dict]:
    """Retrieve analyses with optional filtering. Returns newest first."""
    conn = get_connection()
    try:
        cur  = conn.cursor()
        sql  = "SELECT * FROM analyses WHERE 1=1"
        args = []

        if filters:
            if filters.get("language") and filters["language"] != "All Languages":
                sql += " AND language=?"
                args.append(filters["language"])
            if filters.get("status") and filters["status"] != "All Status":
                sql += " AND status=?"
                args.append(filters["status"])
            if filters.get("filename"):
                # Treat % and _ typed by the user literally.
                term = re.sub(r"([\\%_])", r"\\\1", filters["filename"])
                sql += " AND filename LIKE ? ESCAPE '\\'"
                args.append(f"%{term}%")
            if filters.get("date_from"):
                sql += " AND analysis_date >= ?"
                args.append(filters["date_from"])
            if filters.get("date_to"):
                sql += " AND analysis_date <= ?"
                args.append(filters["date_to"])

        sql += " ORDER BY analysis_date DESC"

        if filters and filters.get("limit"):
            sql += " LIMIT ?"
            args.append(filters["limit"])

        cur.execute(sql, args)
        return [dict(r) for r in cur.fetchall()]
    except Exception as e:
        from utils.logger import get_logger
        get_logger().error(f"get_all_analyses failed: {e}")
        return []
    finally:
        conn.close()


def rename_analysis(analysis_id: str, new_filename: str) -> bool:
    """Update the filename of an existing analysis record."""
    new_filename = new_filename.strip()
    if not new_filename:
        return False
    conn = get_connection()
    try:
        conn.execute(
            "UPDATE analyses SET filename=? WHERE id=?",
            (new_filename, analysis_id),
        )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        return False
    finally:
        conn.close()


def delete_analysis(analysis_id: str) -> bool:
    conn = get_connection()
    try:
        conn.execute("DELETE FROM analyses WHERE id=?", (analysis_id,))
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        return False
    finally:
        conn.close()


# ── Dashboard statistics ───────────────────────────────────────────────────────

def get_dashboard_stats(days: int | None = None) -> dict:
    """Compute all KPI and chart data from real saved records."""
    conn = get_connection()
    try:
        cur   = conn.cursor()
        args  = []
        where = ""

        if days:
            # Whole calendar days: 1 = today, 7 = today and the six days before.
            start  = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            cutoff = (start - timedelta(days=days - 1)).isoformat()
            where  = " WHERE analysis_date >= ?"
            args   = [cutoff]

        # Total analyses
        cur.execute(f"SELECT COUNT(*) FROM analyses{where}", args)
        total = cur.fetchone()[0]

        # Total bugs detected
        cur.execute(f"SELECT COALESCE(SUM(bugs_detected),0) FROM analyses{where}", args)
        total_bugs = cur.fetchone()[0]

        # Clean programs (zero bugs)
        if where:
            cur.execute(
                "SELECT COUNT(*) FROM analyses WHERE analysis_date >= ? AND bugs_detected=0 AND status != 'Failed'",
                args,
            )
        else:
            cur.execute("SELECT COUNT(*) FROM analyses WHERE bugs_detected=0 AND status != 'Failed'")
        clean = cur.fetchone()[0]

        # Fixes suggested
        if where:
            cur.execute(f"""
                SELECT COUNT(*) FROM suggested_fixes sf
                JOIN analyses a ON sf.analysis_id=a.id{where}
            """, args)
        else:
            cur.execute("SELECT COUNT(*) FROM suggested_fixes")
        fixes = cur.fetchone()[0]

        # Bug distribution by language (only languages with bugs > 0)
        cur.execute(f"""
            SELECT language, COALESCE(SUM(bugs_detected),0) AS total_bugs
            FROM analyses{where}
            GROUP BY language
            HAVING total_bugs > 0
            ORDER BY total_bugs DESC
        """, args)
        lang_dist = {r["language"]: int(r["total_bugs"]) for r in cur.fetchall()}

        # Bug type distribution from diagnostic_findings
        if where:
            cur.execute(f"""
                SELECT df.bug_type, COUNT(*) AS cnt
                FROM diagnostic_findings df
                JOIN analyses a ON df.analysis_id=a.id{where}
                AND df.bug_type IS NOT NULL AND df.bug_type != ''
                GROUP BY df.bug_type
                ORDER BY cnt DESC
            """, args)
        else:
            cur.execute("""
                SELECT bug_type, COUNT(*) AS cnt
                FROM diagnostic_findings
                WHERE bug_type IS NOT NULL AND bug_type != ''
                GROUP BY bug_type
                ORDER BY cnt DESC
            """)
        bug_types = {r["bug_type"]: r["cnt"] for r in cur.fetchall()}

        # Daily analysis trend
        if days:
            cur.execute("""
                SELECT DATE(analysis_date) AS day, COUNT(*) AS cnt
                FROM analyses
                WHERE analysis_date >= ?
                GROUP BY day
                ORDER BY day
            """, args)
        else:
            cur.execute("""
                SELECT DATE(analysis_date) AS day, COUNT(*) AS cnt
                FROM analyses
                GROUP BY day
                ORDER BY day
            """)
        trend = [{"date": r["day"], "count": r["cnt"]} for r in cur.fetchall()]

        return {
            "total_analyses":       total,
            "bugs_detected":        total_bugs,
            "clean_programs":       clean,
            "fixes_suggested":      fixes,
            "lang_distribution":    lang_dist,
            "bug_type_distribution": bug_types,
            "trend":                trend,
        }
    except Exception as e:
        from utils.logger import get_logger
        get_logger().error(f"get_dashboard_stats failed: {e}")
        return {
            "total_analyses": 0, "bugs_detected": 0,
            "clean_programs": 0, "fixes_suggested": 0,
            "lang_distribution": {}, "bug_type_distribution": {}, "trend": [],
        }
    finally:
        conn.close()


def get_model_evaluation() -> dict | None:
    """Return the most recent model evaluation record, or None if unavailable."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM model_evaluations ORDER BY evaluated_at DESC LIMIT 1")
        row = cur.fetchone()
        return dict(row) if row else None
    except Exception:
        return None
    finally:
        conn.close()


def insert_model_evaluation(eval_data: dict) -> bool:
    conn = get_connection()
    try:
        conn.execute("""
            INSERT INTO model_evaluations
            (model_name, accuracy, precision_score, recall_score, f1_score, roc_auc, evaluated_at)
            VALUES (?,?,?,?,?,?,?)
        """, (
            eval_data.get("model_name", "Random Forest"),
            eval_data.get("accuracy"),
            eval_data.get("precision"),
            eval_data.get("recall"),
            eval_data.get("f1"),
            eval_data.get("roc_auc"),
            eval_data.get("evaluated_at", datetime.now().isoformat()),
        ))
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        return False
    finally:
        conn.close()
