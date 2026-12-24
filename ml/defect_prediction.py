# ml/defect_prediction.py - Random Forest defect prediction

import numpy as np
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import RF_DEFECT_THRESHOLD
from ml.model_loader import get_defect_model
from ml.model_training import FEATURE_NAMES
from utils.logger import get_logger

log = get_logger("ml.defect")


def predict_defect(metrics: dict) -> dict:
    """
    Given a metrics dict, return defect probability and prediction.
    Missing features are set to 0 ("no history known") and listed in the result.
    """
    model = get_defect_model()
    if model is None:
        return {
            "available": False,
            "reason": "Defect model not trained. Run ml/model_training.py first.",
        }

    feature_vector = []
    missing = []
    for feat in FEATURE_NAMES:
        val = metrics.get(feat)
        if val is None or val == "N/A":
            feature_vector.append(np.nan)
            missing.append(feat)
        else:
            try:
                feature_vector.append(float(val))
            except (TypeError, ValueError):
                feature_vector.append(np.nan)
                missing.append(feat)

    X = np.array(feature_vector).reshape(1, -1)
    X = np.where(np.isnan(X), 0.0, X)

    try:
        prob = float(model.predict_proba(X)[0][1])
        pred = int(prob >= RF_DEFECT_THRESHOLD)

        # Feature importances
        importances = model.feature_importances_
        fi = sorted(zip(FEATURE_NAMES, importances), key=lambda x: -x[1])

        return {
            "available": True,
            "defect_probability": round(prob, 4),
            "prediction": pred,
            "label": "Defect Likely" if pred == 1 else "Clean",
            "threshold": RF_DEFECT_THRESHOLD,
            "missing_features": missing,
            "feature_importances": [{"feature": f, "importance": round(float(i), 4)} for f, i in fi],
            "note": "Prediction based on synthetic-trained model. Use as decision support only.",
        }
    except Exception as e:
        log.error(f"predict_defect error: {e}")
        return {"available": False, "reason": str(e)}
