import threading
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression

FEATURE_NAMES = (
    "same_phone",
    "same_address_exact",
    "fuzzy_address_sim",
    "diff_complement",
    "mother_sim",
    "same_email",
    "same_surname_bairro",
    "name_sim_same_bairro",
    "maps_location_match",
)


def _bootstrap_dataset() -> tuple[np.ndarray, np.ndarray]:
    """Calibrated domain training pairs (1 = same household, 0 = distinct household)."""
    samples: list[tuple[list[float], int]] = [
        # Negative examples (distinct households)
        ([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], 0),
        ([0.0, 0.0, 0.2, 0.0, 0.1, 0.0, 0.0, 0.1, 0.0], 0),
        ([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.25, 0.0], 0),
        ([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.45, 0.0], 0),
        ([0.0, 0.0, 0.35, 0.0, 0.25, 0.0, 1.0, 0.30, 0.0], 0),
        ([0.0, 0.0, 0.50, 0.0, 0.30, 0.0, 0.0, 0.0, 0.0], 0),
        ([0.0, 0.0, 0.0, 0.0, 0.50, 0.0, 0.0, 0.0, 0.0], 0),
        ([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.60, 0.0], 0),
        ([0.0, 1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0], 0),
        ([0.0, 1.0, 1.0, 1.0, 0.0, 0.0, 1.0, 0.30, 1.0], 0),
        ([0.0, 0.0, 0.80, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0], 0),
        ([0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0], 0),
        ([0.0, 0.0, 0.40, 0.0, 0.45, 0.0, 0.0, 0.40, 0.0], 0),
        ([0.0, 0.0, 0.0, 1.0, 0.20, 0.0, 1.0, 0.20, 0.0], 0),
        ([0.0, 0.0, 0.60, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], 0),
        # Positive examples (same household / duplicate attempt)
        ([1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], 1),
        ([1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.35, 0.0], 1),
        ([1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0], 1),
        ([1.0, 1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0], 1),
        ([0.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], 1),
        ([0.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0], 1),
        ([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0], 1),
        ([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.35, 0.95], 1),
        ([0.0, 1.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.40, 1.0], 1),
        ([0.0, 0.0, 0.72, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], 1),
        ([0.0, 0.0, 0.74, 0.0, 0.88, 0.0, 1.0, 0.45, 0.0], 1),
        ([0.0, 0.0, 0.0, 0.0, 0.82, 0.0, 0.0, 0.0, 0.0], 1),
        ([0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0], 1),
        ([0.0, 0.0, 0.0, 0.0, 0.75, 0.0, 1.0, 0.30, 0.0], 1),
        ([0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 0.40, 0.0], 1),
        ([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.85, 0.0], 1),
        ([0.0, 0.0, 0.70, 0.0, 0.72, 0.0, 0.0, 0.0, 0.0], 1),
        ([1.0, 0.0, 0.75, 0.0, 0.90, 1.0, 1.0, 0.60, 1.0], 1),
    ]
    X = np.array([row[0] for row in samples], dtype=np.float64)
    y = np.array([row[1] for row in samples], dtype=np.int64)
    return X, y


class HouseholdDuplicateClassifier:
    """Explainable scikit-learn LogisticRegression classifier with human-in-the-loop retraining."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model = LogisticRegression(C=5.0, max_iter=500, random_state=42)
        self._real_samples = 0
        self._mode = "bootstrap"
        X_base, y_base = _bootstrap_dataset()
        self._model.fit(X_base, y_base)

    def predict_probabilities(self, feature_matrix: np.ndarray) -> np.ndarray:
        """Predict probability [0.0, 1.0] that each candidate pair belongs to the same household."""
        if feature_matrix.size == 0:
            return np.array([], dtype=np.float64)
        with self._lock:
            return self._model.predict_proba(feature_matrix)[:, 1]

    def retrain_from_samples(
        self, X_real: np.ndarray | None, y_real: np.ndarray | None
    ) -> dict[str, Any]:
        """Retrain LogisticRegression combining calibrated bootstrap with reviewed real cases."""
        X_base, y_base = _bootstrap_dataset()
        base_weights = np.ones(len(y_base), dtype=np.float64)

        with self._lock:
            model = LogisticRegression(C=5.0, max_iter=500, random_state=42)
            if X_real is not None and y_real is not None and len(y_real) > 0:
                real_weights = np.full(len(y_real), 3.0, dtype=np.float64)
                X_all = np.vstack([X_base, X_real])
                y_all = np.concatenate([y_base, y_real])
                weights = np.concatenate([base_weights, real_weights])
                model.fit(X_all, y_all, sample_weight=weights)
                self._real_samples = int(len(y_real))
                self._mode = "hybrid_reviewed"
                total_samples = int(len(y_all))
            else:
                model.fit(X_base, y_base, sample_weight=base_weights)
                self._real_samples = 0
                self._mode = "bootstrap"
                total_samples = int(len(y_base))

            self._model = model
            return self._status_unlocked(total_training_samples=total_samples)

    def _status_unlocked(self, total_training_samples: int | None = None) -> dict[str, Any]:
        coefs = self._model.coef_[0]
        weights = {
            name: round(float(coef), 3)
            for name, coef in zip(FEATURE_NAMES, coefs, strict=True)
        }
        return {
            "algorithm": "LogisticRegression (scikit-learn) + TF-IDF Char N-Grams + Google Maps",
            "trained": True,
            "mode": self._mode,
            "real_samples": self._real_samples,
            "total_training_samples": total_training_samples
            if total_training_samples is not None
            else int(len(_bootstrap_dataset()[1]) + self._real_samples),
            "threshold": 50,
            "feature_weights": weights,
        }

    def get_status(self) -> dict[str, Any]:
        """Return current classifier metadata and learned feature weights."""
        with self._lock:
            return self._status_unlocked()


household_classifier = HouseholdDuplicateClassifier()
