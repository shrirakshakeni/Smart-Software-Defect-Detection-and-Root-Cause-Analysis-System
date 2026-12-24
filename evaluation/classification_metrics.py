# evaluation/classification_metrics.py
# Shared metrics helpers used by all classifiers.

import os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


def compute_metrics(y_true, y_pred, model_name: str = "",
                    y_prob=None, average: str = "weighted") -> dict:
    """
    Compute accuracy, precision, recall, F1, confusion matrix.
    Returns a consistent dict used by all comparison functions.
    """
    from sklearn.metrics import (
        accuracy_score, precision_score, recall_score,
        f1_score, confusion_matrix, classification_report,
    )
    classes = sorted(set(list(y_true) + list(y_pred)))
    result = {
        "available":   True,
        "model_name":  model_name,
        "accuracy":    round(accuracy_score(y_true, y_pred), 4),
        "precision":   round(precision_score(y_true, y_pred, average=average,
                                              zero_division=0), 4),
        "recall":      round(recall_score(y_true, y_pred, average=average,
                                           zero_division=0), 4),
        "f1":          round(f1_score(y_true, y_pred, average=average,
                                       zero_division=0), 4),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=classes).tolist(),
        "class_labels": classes,
        "classification_report": classification_report(y_true, y_pred, zero_division=0),
        "averaging_method": average,
    }
    if y_prob is not None:
        try:
            from sklearn.metrics import roc_auc_score
            result["roc_auc"] = round(roc_auc_score(y_true, y_prob), 4)
        except Exception:
            pass
    return result
