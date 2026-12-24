# backend/analysis_engine.py - Orchestrates the full analysis pipeline

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.validation_pipeline import validate_pipeline
from backend.fault_localization import localize_faults
from backend.evidence_fusion import fuse_evidence
from backend.recommendation_engine import generate_fixes
from backend.root_cause import analyze_root_cause
from ml.defect_prediction import predict_defect
from ml.explainability import explain_prediction
from ml.feature_extraction import extract_features
from utils.helpers import now_iso, generate_analysis_id
from utils.validators import sanitize_log_input
from utils.logger import get_logger

log = get_logger("backend.engine")


def run_analysis(payload: dict) -> dict:
    """
    Main analysis pipeline with mandatory pre-analysis validation.

    payload keys:
        code          str   – source code
        filename      str   – original filename
        language      str   – user-selected language or 'Auto Detect'
        error_logs    str   – optional compiler/runtime errors
        stack_trace   str   – optional stack trace
        app_logs      str   – optional application logs
        coverage_data str   – optional JSON coverage matrix
        options       dict  – {detect_bugs, root_cause, fault_localization,
                               explainable_ai, suggest_fixes}
    """
    # One line-ending style, no BOM: tools then agree on line numbers.
    code          = (payload.get("code") or "").replace("\r\n", "\n").replace("\r", "\n")
    code          = code.lstrip("\ufeff")
    filename      = payload.get("filename") or ""
    user_lang     = payload.get("language") or "Auto Detect"
    error_logs    = sanitize_log_input(payload.get("error_logs", "") or "")
    stack_trace   = sanitize_log_input(payload.get("stack_trace", "") or "")
    app_logs      = sanitize_log_input(payload.get("app_logs", "") or "")
    coverage_data = payload.get("coverage_data") or ""
    options       = payload.get("options") or {}

    analysis_id = generate_analysis_id(filename or "untitled", now_iso())
    started_at  = now_iso()

    result = {
        "id":                 analysis_id,
        "filename":           filename,
        "analysis_date":      started_at,
        "status":             "Pending",
        "code_text":          code,
        "error_logs":         error_logs,
        "stack_trace":        stack_trace,
        "app_logs":           app_logs,
        "coverage_data":      coverage_data,
        "language":           None,
        "findings":           [],
        "validation_errors":  [],   # separate from bug findings
        "validation_warnings": [],  # separate from bug findings
        "bugs_detected":      0,
        "metrics":            {},
        "defect_prediction":  {},
        "root_cause":         {},
        "fault_localization": {},
        "evidence_fusion":    {},
        "explainability":     {},
        "fixes":              [],
        "root_causes":        [],
        "coverage_results":   [],
        # ── Extended NLP / ML outputs (separate from confirmed findings) ──
        "nlp_preprocessing":  {},   # tokenised input, embedding info
        "svm_prediction":     {},   # SVM root-cause comparison result
        "nb_prediction":      {},   # Naive Bayes root-cause comparison result
        "xgboost_prediction": {},   # XGBoost defect prediction comparison
        "similarity_matches": {},   # cosine-similarity historical matches
        "kmeans_cluster":     {},   # K-Means cluster assignment
        "pipeline_notes":     [],
    }

    # ══════════════════════════════════════════════════════════════════════════
    # PHASE A: MANDATORY VALIDATION
    # Runs before any ML prediction or static analysis.
    # Validation errors are stored separately from bug findings.
    # ══════════════════════════════════════════════════════════════════════════

    vr = validate_pipeline(
        code          = code,
        filename      = filename,
        user_lang     = user_lang,
        error_logs    = error_logs,
        stack_trace   = stack_trace,
        coverage_data = coverage_data,
    )

    result["validation_errors"]   = vr.validation_errors
    result["validation_warnings"] = vr.validation_warnings

    # Store the validated language immediately so the result is consistent
    result["language"] = vr.validated_language

    if not vr.may_proceed:
        result["status"]      = "Validation Failed"
        result["pipeline_notes"].append(
            f"Analysis blocked by validation: {vr.blocked_reason}"
        )
        result["pipeline_notes"].append(
            "Validation errors are listed separately from program defects. "
            "Fix the validation issue and re-submit."
        )
        log.warning(
            f"id={analysis_id} filename={filename!r} "
            f"validation_blocked reason={vr.blocked_reason!r}"
        )
        return result

    # Log validation warnings to pipeline notes so the UI can show them
    for w in vr.validation_warnings:
        result["pipeline_notes"].append(f"[Validation] {w['message']}")

    language = vr.validated_language
    result["pipeline_notes"].append(
        f"Validation passed. Language resolved: {language} "
        f"(user={vr.user_language or 'Auto'}, "
        f"ext={vr.extension_language or 'unknown'}, "
        f"content={vr.content_language or 'unknown'}, "
        f"extension_status={vr.extension_status}, "
        f"three_way_mismatch={vr.three_way_mismatch})."
    )

    # ══════════════════════════════════════════════════════════════════════════
    # PHASE B: ANALYSIS
    # Only reached when validation passes (may_proceed == True).
    # ══════════════════════════════════════════════════════════════════════════

    # ── Step 1: Static analysis ───────────────────────────────────────────────
    if options.get("detect_bugs", True):
        analyzer_result = _run_analyzer(language, code, filename)
        result["findings"]      = analyzer_result.get("findings", [])
        result["metrics"]       = analyzer_result.get("metrics", {})
        result["bugs_detected"] = analyzer_result.get("bugs_found", 0)
        result["analyzer_failed"] = analyzer_result.get("analyzer_failed", False)
        if analyzer_result.get("compiler_available") is False \
                or analyzer_result.get("node_available") is False:
            result["pipeline_notes"].append(
                f"The {language} compiler/runtime is not installed, so compiler "
                "diagnostics are missing from this analysis.")
        result["functions"]     = analyzer_result.get("functions", [])
        result["classes"]       = analyzer_result.get("classes", [])
        result["pipeline_notes"].append(
            f"Static analysis ({language}): "
            f"{len(result['findings'])} finding(s), "
            f"{result['bugs_detected']} classified as bugs."
        )
    else:
        result["pipeline_notes"].append("Bug detection skipped (not selected).")

    # ── Step 2: Root-cause analysis (logs when given, otherwise findings) ─────
    if options.get("root_cause", True):
        rca = analyze_root_cause(
            result["findings"],
            "\n".join(filter(None, [error_logs, stack_trace, app_logs])),
        )
        result["root_cause"] = rca
        if rca.get("available"):
            result["root_causes"] = rca.get("top3", [])
            result["pipeline_notes"].append(
                f"Root cause: '{rca['top_category']}' (based on {rca['basis']})."
            )
        else:
            result["pipeline_notes"].append(f"Root cause: {rca.get('reason', 'skipped')}")
    else:
        result["pipeline_notes"].append("Root cause analysis skipped (not selected).")

    # ── Step 3: Defect prediction (ML) ────────────────────────────────────────
    features      = extract_features({"metrics": result["metrics"]})
    defect_result = predict_defect(features)
    result["defect_prediction"] = defect_result
    if defect_result.get("available"):
        result["metrics"]["defect_prob"] = defect_result["defect_probability"]
        result["pipeline_notes"].append(
            f"Defect model: probability={defect_result['defect_probability']}, "
            f"label='{defect_result['label']}'."
        )
    else:
        result["pipeline_notes"].append(
            f"Defect model: {defect_result.get('reason', 'unavailable')}"
        )

    # ── Step 4: Fault localisation (Ochiai) ───────────────────────────────────
    if options.get("fault_localization", False):
        if coverage_data and coverage_data.strip():
            fl = localize_faults(coverage_data)
        else:
            fl = {"available": False, "reason": "No coverage data provided."}
        result["fault_localization"] = fl
        if fl.get("available"):
            result["coverage_results"] = fl.get("ranked_statements", [])
            result["pipeline_notes"].append(
                f"Fault localisation: {len(result['coverage_results'])} statements ranked."
            )
        else:
            result["pipeline_notes"].append(
                f"Fault localisation: {fl.get('reason', 'skipped')}"
            )
    else:
        fl = {"available": False, "reason": "Not selected."}
        result["fault_localization"] = fl
        result["pipeline_notes"].append(
            "Fault localisation skipped (not selected or no coverage)."
        )

    # ── Step 5: Evidence fusion ────────────────────────────────────────────────
    ef = fuse_evidence(defect_result, result["fault_localization"])
    result["evidence_fusion"] = ef
    if ef.get("available"):
        result["pipeline_notes"].append(
            f"Evidence fusion: top priority line "
            f"{ef['top_priority']['line_number']} "
            f"(score={ef['top_priority']['priority_score']:.4f})."
        )
    else:
        result["pipeline_notes"].append(
            f"Evidence fusion: {ef.get('reason', 'unavailable')}"
        )

    # ── Step 6: Explainability ─────────────────────────────────────────────────
    if options.get("explainable_ai", True):
        xai = explain_prediction(result["metrics"], defect_result)
        result["explainability"] = xai
    else:
        result["pipeline_notes"].append("XAI skipped (not selected).")

    # ── Step 7: Fix suggestions ────────────────────────────────────────────────
    if options.get("suggest_fixes", True):
        fixes = generate_fixes(result["findings"], code, language)
        result["fixes"] = fixes
        result["pipeline_notes"].append(f"Fix suggestions: {len(fixes)} generated.")
    else:
        result["pipeline_notes"].append("Fix suggestions skipped (not selected).")

    # ── Step 8: Extended NLP / ML (comparison models, never overwrite findings) ─
    combined_log = "\n".join(filter(None, [error_logs, stack_trace, app_logs]))
    _run_extended_analysis(result, combined_log, combined_log)

    # ── Step 9: Final status ───────────────────────────────────────────────────
    # Status reflects what analysis actually found — not just the absence of bugs.
    # "No Bugs" is only set when analysis completed and found nothing AND
    # there are no validation warnings about content confidence.
    if result.get("analyzer_failed"):
        result["status"] = "Failed"
    elif result["bugs_detected"] > 0:
        result["status"] = "Bug Found"
    elif any(
        w["code"] in ("CONTENT_LANGUAGE_MISMATCH", "LOW_CONTENT_CONFIDENCE")
        for w in result["validation_warnings"]
    ):
        # Analysis completed but content confidence was low — do not claim clean
        result["status"] = "Analysis Complete (Low Confidence)"
    else:
        result["status"] = "No Bugs"

    log.info(
        f"Analysis complete: id={analysis_id} lang={language} "
        f"bugs={result['bugs_detected']} status={result['status']} "
        f"val_warnings={len(result['validation_warnings'])}"
    )
    return result


def _run_analyzer(language: str, code: str, filename: str) -> dict:
    """Route to the correct language analyzer. Never silently swaps analyzers."""
    _EMPTY = {
        "findings": [], "bugs_found": 0, "metrics": {},
        "functions": [], "classes": [],
    }
    try:
        if language == "Python":
            from analyzers.python_analyzer import analyze
        elif language == "Java":
            from analyzers.java_analyzer import analyze
        elif language == "JavaScript":
            from analyzers.javascript_analyzer import analyze
        elif language == "C":
            from analyzers.c_analyzer import analyze
        else:
            log.warning(f"No analyzer for language: {language!r}")
            return _EMPTY
        return analyze(code, filename)
    except Exception as e:
        log.exception(f"Analyzer error ({language}): {e}")
        return {
            "findings": [{
                "bug_type":    "Analyzer Error",
                "severity":    "Info",
                "line_number": 0,
                "message":     str(e),
                "description": f"The {language} analyzer raised an exception: {e}. "
                               "This is an internal error, not a defect in your code.",
                "source":      "static",
            }],
            "bugs_found": 0,
            "metrics":    {},
            "functions":  [],
            "classes":    [],
            "analyzer_failed": True,
        }


def _run_extended_analysis(result: dict, log_text: str, query_text: str):
    """
    Run extended NLP / comparison-model steps.
    All results go into separate result keys — never into 'findings'.
    Failures are caught per-step so one unavailable model doesn't block others.
    """
    # ── NLP preprocessing ─────────────────────────────────────────────────────
    try:
        from nlp.text_preprocessing import tokenise, normalise
        norm   = normalise(log_text) if log_text else ""
        tokens = tokenise(log_text)  if log_text else []
        result["nlp_preprocessing"] = {
            "available":        bool(log_text),
            "original_text":    log_text[:300] if log_text else "",
            "normalised_text":  norm[:300],
            "tokens":           tokens[:50],
            "token_count":      len(tokens),
        }
    except Exception as e:
        result["nlp_preprocessing"] = {"available": False, "reason": str(e)}

    # ── Embedding metadata ────────────────────────────────────────────────────
    try:
        from nlp.word2vec_model import get_embedding_model
        em  = get_embedding_model()
        vec = em.embed_text(log_text) if log_text else None
        result["nlp_preprocessing"]["embedding_available"] = em.backend != "untrained"
        result["nlp_preprocessing"]["embedding_backend"]   = em.backend
        result["nlp_preprocessing"]["embedding_dim"]       = em.vector_size
        result["nlp_preprocessing"]["vocab_size"]          = em.vocab_size
        result["nlp_preprocessing"]["has_embedding"]       = vec is not None
    except Exception:
        pass

    # ── SVM comparison prediction ─────────────────────────────────────────────
    if log_text and log_text.strip():
        try:
            from ml.svm_classifier import classify_log_svm
            result["svm_prediction"] = classify_log_svm(log_text)
        except Exception as e:
            result["svm_prediction"] = {"available": False, "reason": str(e)}

    # ── Naive Bayes comparison prediction ─────────────────────────────────────
    if log_text and log_text.strip():
        try:
            from ml.naive_bayes_classifier import classify_log_nb
            result["nb_prediction"] = classify_log_nb(log_text)
        except Exception as e:
            result["nb_prediction"] = {"available": False, "reason": str(e)}

    # ── XGBoost defect prediction ─────────────────────────────────────────────
    try:
        from ml.xgboost_predictor import predict_defect_xgb
        result["xgboost_prediction"] = predict_defect_xgb(result.get("metrics", {}))
    except Exception as e:
        result["xgboost_prediction"] = {"available": False, "reason": str(e)}

    # ── Historical cosine similarity ──────────────────────────────────────────
    if query_text and query_text.strip():
        try:
            from nlp.cosine_similarity import find_similar_errors
            from database.analysis_repository import get_all_analyses, attach_bug_types
            history = attach_bug_types(get_all_analyses({"limit": 200}))
            exclude = result.get("id")
            result["similarity_matches"] = find_similar_errors(
                query_text, history, top_k=5, threshold=0.25,
                exclude_id=exclude, use_embeddings=False,
            )
        except Exception as e:
            result["similarity_matches"] = {"available": False, "reason": str(e)}

    # ── K-Means clustering of past error logs, plus this one ──────────────────
    try:
        from ml.kmeans_clustering import cluster_logs, _MIN_SAMPLES
        from database.analysis_repository import get_all_analyses
        history  = get_all_analyses({"limit": 300})
        log_pool = [
            " ".join(filter(None, [r.get("error_logs", ""), r.get("stack_trace", "")]))
            for r in history
        ]
        log_pool = [t for t in log_pool if t.strip()]
        if log_text and log_text.strip():
            log_pool.insert(0, log_text)
        if len(log_pool) >= _MIN_SAMPLES:
            cluster_result = cluster_logs(log_pool, k=min(6, len(log_pool) // 2))
            if log_text and log_text.strip() and cluster_result.get("available"):
                cluster_result["current_cluster"] = cluster_result["assignments"].get(0)
        else:
            cluster_result = {
                "available": False,
                "reason": f"Only {len(log_pool)} historical error records; "
                          f"minimum {_MIN_SAMPLES} required for clustering.",
            }
        result["kmeans_cluster"] = cluster_result
    except Exception as e:
        result["kmeans_cluster"] = {"available": False, "reason": str(e)}
