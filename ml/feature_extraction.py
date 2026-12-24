# ml/feature_extraction.py - Extract ML-ready numeric features from analyzer output

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


def extract_features(analyzer_result: dict) -> dict:
    """
    Map analyzer output to the numeric feature dict expected by predict_defect().
    Returns a dict keyed on FEATURE_NAMES. Missing values are None (not invented).
    """
    m = analyzer_result.get("metrics", {})

    return {
        "loc":             m.get("loc"),
        "cyclomatic":      m.get("cyclomatic"),
        "halstead_volume": m.get("halstead_volume"),
        "code_churn":      m.get("code_churn"),        # None unless history provided
        "num_authors":     m.get("num_authors"),        # None unless history provided
        "nesting_depth":   m.get("nesting_depth"),
        "fan_out":         m.get("fan_out"),
        "past_defects":    m.get("past_defects"),       # None unless history provided
        "test_coverage":   m.get("test_coverage"),      # None unless coverage provided
    }
