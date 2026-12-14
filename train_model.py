"""Train and evaluate the ML model for order priority classification."""

import csv
import pickle
from pathlib import Path

from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from time_normalizer import normalize_time_to_days

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "data" / "orders_dataset.csv"
MODEL_DIR = BASE_DIR / "models"
MODEL_PATH = MODEL_DIR / "order_priority_model.pkl"


def load_dataset(csv_path: Path) -> tuple[list[str], list[str]]:
    descriptions: list[str] = []
    priorities: list[str] = []
    with csv_path.open("r", encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        for row in reader:
            desc = (row.get("product_description") or "").strip()
            prio = (row.get("priority") or "").strip()
            if desc and prio:
                descriptions.append(normalize_time_to_days(desc))
                priorities.append(prio)
    return descriptions, priorities


def build_pipeline(classifier_name: str = "logistic") -> Pipeline:
    vectorizer = TfidfVectorizer(
        lowercase=True,
        strip_accents=None,
        ngram_range=(1, 2),
        max_features=3000,
    )
    if classifier_name == "random_forest":
        clf = RandomForestClassifier(n_estimators=200, random_state=42, class_weight="balanced")
    else:
        clf = LogisticRegression(max_iter=1000, random_state=42, class_weight="balanced")

    return Pipeline([
        ("tfidf", vectorizer),
        ("classifier", clf),
    ])


def train_and_save() -> None:
    descriptions, priorities = load_dataset(DATA_PATH)
    X_train, X_test, y_train, y_test = train_test_split(
        descriptions,
        priorities,
        test_size=0.2,
        random_state=42,
        stratify=priorities,
    )

    candidates = {
        "logistic": build_pipeline("logistic"),
        "random_forest": build_pipeline("random_forest"),
    }

    best_name = None
    best_pipeline = None
    best_acc = -1.0

    for name, pipeline in candidates.items():
        pipeline.fit(X_train, y_train)
        preds = pipeline.predict(X_test)
        acc = accuracy_score(y_test, preds)
        print(f"=== Model: {name} | Test Accuracy: {acc:.4f} ===")
        print(classification_report(y_test, preds, zero_division=0))
        if acc > best_acc:
            best_acc = acc
            best_name = name
            best_pipeline = pipeline

    # Retrain best pipeline on full dataset for production inference
    assert best_pipeline is not None
    final_pipeline = build_pipeline(best_name)
    final_pipeline.fit(descriptions, priorities)

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    artifact = {
        "model_name": best_name,
        "accuracy": best_acc,
        "pipeline": final_pipeline,
        "classes": list(final_pipeline.classes_),
    }
    with MODEL_PATH.open("wb") as file:
        pickle.dump(artifact, file)

    print(f"Saved best model ({best_name}, test_acc={best_acc:.4f}) to {MODEL_PATH}")


if __name__ == "__main__":
    train_and_save()
