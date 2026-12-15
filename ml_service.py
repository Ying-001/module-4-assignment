"""Machine Learning service for predicting order priority from product descriptions."""

import pickle
from pathlib import Path

from logging_config import logger
from time_normalizer import normalize_time_to_days, priority_from_delivery_days

BASE_DIR = Path(__file__).resolve().parent
MODEL_PATH = BASE_DIR / "models" / "order_priority_model.pkl"

_model_artifact: dict | None = None


def load_ml_model() -> dict:
    global _model_artifact
    if _model_artifact is not None:
        return _model_artifact

    if not MODEL_PATH.exists():
        raise RuntimeError(f"ML model file not found: {MODEL_PATH}. Run train_model.py first.")

    try:
        with MODEL_PATH.open("rb") as file:
            _model_artifact = pickle.load(file)
        logger.info(
            "ML model loaded successfully from %s (model=%s)",
            MODEL_PATH.name,
            _model_artifact.get("model_name"),
        )
        return _model_artifact
    except Exception as exc:
        logger.error("Failed to load ML model from %s: %s", MODEL_PATH, exc)
        raise RuntimeError(f"Could not load ML model: {exc}") from exc


def predict_priority(product_description: str) -> dict:
    cleaned = product_description.strip()
    time_priority = priority_from_delivery_days(cleaned)

    artifact = load_ml_model()
    pipeline = artifact["pipeline"]
    classes = artifact.get("classes") or list(pipeline.classes_)
    model_name = str(artifact.get("model_name", "tfidf_classifier"))

    normalized = normalize_time_to_days(cleaned)
    predicted = str(pipeline.predict([normalized])[0])
    if time_priority is not None:
        predicted = time_priority
        model_name = "delivery_time_rule"

    proba_values = pipeline.predict_proba([normalized])[0]
    probabilities = {
        str(label): round(float(prob), 4)
        for label, prob in zip(classes, proba_values)
    }

    return {
        "product_description": cleaned,
        "predicted_priority": predicted,
        "probabilities": probabilities,
        "model_name": model_name,
    }
