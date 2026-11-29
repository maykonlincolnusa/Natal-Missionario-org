import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.maps_service import haversine_meters
from app.ml_classifier import household_classifier

_STREET_PREFIXES = {
    "r",
    "rua",
    "av",
    "avenida",
    "tv",
    "travessa",
    "al",
    "alameda",
    "est",
    "estrada",
    "pça",
    "pca",
    "praca",
    "rod",
    "rodovia",
    "viela",
    "beco",
}

_NAME_CONNECTORS = {"da", "de", "do", "dos", "das", "e"}
_NAME_SUFFIXES = {"filho", "filha", "junior", "jr", "neto", "neta", "sobrinho", "sobrinha"}


def normalize_text(value: str | None) -> str:
    """Lowercase, strip accents, remove punctuation, and collapse whitespace."""
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", " ", ascii_only.lower())
    return " ".join(cleaned.split())


def normalize_street(value: str | None) -> str:
    """Normalize street name stripping common Brazilian street type prefixes."""
    normalized = normalize_text(value)
    if not normalized:
        return ""
    tokens = normalized.split()
    while tokens and tokens[0] in _STREET_PREFIXES:
        tokens.pop(0)
    return " ".join(tokens)


def extract_surname(nome: str | None) -> str | None:
    """Extract the most relevant family surname token from a full name."""
    normalized = normalize_text(nome)
    if not normalized:
        return None
    tokens = [t for t in normalized.split() if t not in _NAME_CONNECTORS and t not in _NAME_SUFFIXES]
    if len(tokens) < 2:
        return None
    last = tokens[-1]
    return last if len(last) >= 3 else None


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def _compute_char_similarities(target: str, corpus: list[str]) -> list[float]:
    """Compute TF-IDF char n-gram cosine similarity blended with SequenceMatcher ratio."""
    scores = [0.0] * len(corpus)
    if len(target) < 4 or not corpus:
        return scores

    valid_indices = [idx for idx, doc in enumerate(corpus) if len(doc) >= 4]
    if not valid_indices:
        return scores

    valid_docs = [corpus[idx] for idx in valid_indices]
    try:
        vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 3), use_idf=False)
        matrix = vectorizer.fit_transform([target, *valid_docs])
        cos_sims = cosine_similarity(matrix[0:1], matrix[1:])[0]
    except ValueError:
        return scores

    for pos, idx in enumerate(valid_indices):
        seq_ratio = SequenceMatcher(None, target, valid_docs[pos]).ratio()
        scores[idx] = 0.5 * float(cos_sims[pos]) + 0.5 * seq_ratio
    return scores


@dataclass
class DuplicateMatch:
    beneficiary_id: int
    protocolo: str
    nome: str
    status: str
    score: int
    reasons: list[str]


@dataclass
class DuplicateAssessment:
    score: int
    flagged: bool
    reasons: list[str]
    matches: list[DuplicateMatch]


def _extract_features_against_records(
    candidate: Any,
    records: list[Any],
) -> tuple[np.ndarray, list[list[str]]]:
    """Extract ML feature vectors and human-readable reasons for candidate vs records."""
    cand_name = normalize_text(getattr(candidate, "nome", None))
    cand_phone = _digits(getattr(candidate, "telefone", None))
    cand_email = (getattr(candidate, "email", None) or "").strip().lower()
    cand_mother = normalize_text(getattr(candidate, "nome_mae", None))
    cand_surname = extract_surname(getattr(candidate, "nome", None))

    cand_no_addr = bool(getattr(candidate, "sem_endereco_fixo", False))
    cand_cep = _digits(getattr(candidate, "endereco_cep", None))
    cand_street = normalize_street(getattr(candidate, "endereco_rua", None))
    cand_number = normalize_text(getattr(candidate, "endereco_numero", None))
    cand_bairro = normalize_text(getattr(candidate, "endereco_bairro", None))
    cand_comp = normalize_text(getattr(candidate, "endereco_complemento", None))
    cand_place_id = getattr(candidate, "maps_place_id", None)
    cand_lat = getattr(candidate, "maps_lat", None)
    cand_lng = getattr(candidate, "maps_lng", None)

    ex_streets = [normalize_street(getattr(r, "endereco_rua", None)) for r in records]
    ex_mothers = [normalize_text(getattr(r, "nome_mae", None)) for r in records]
    ex_names = [normalize_text(getattr(r, "nome", None)) for r in records]

    street_sims = (
        _compute_char_similarities(cand_street, ex_streets)
        if not cand_no_addr and cand_street
        else [0.0] * len(records)
    )
    mother_sims = (
        _compute_char_similarities(cand_mother, ex_mothers)
        if len(cand_mother) >= 5
        else [0.0] * len(records)
    )
    name_sims = (
        _compute_char_similarities(cand_name, ex_names)
        if cand_name
        else [0.0] * len(records)
    )

    feature_rows: list[list[float]] = []
    reasons_per_record: list[list[str]] = []

    for idx, existing in enumerate(records):
        reasons: list[str] = []

        ex_phone = _digits(getattr(existing, "telefone", None))
        same_phone = 1.0 if (cand_phone and ex_phone and cand_phone == ex_phone) else 0.0
        if same_phone:
            reasons.append("Mesmo telefone/WhatsApp")

        ex_no_addr = bool(getattr(existing, "sem_endereco_fixo", False))
        ex_cep = _digits(getattr(existing, "endereco_cep", None))
        ex_street = ex_streets[idx]
        ex_number = normalize_text(getattr(existing, "endereco_numero", None))
        ex_bairro = normalize_text(getattr(existing, "endereco_bairro", None))
        ex_comp = normalize_text(getattr(existing, "endereco_complemento", None))
        ex_place_id = getattr(existing, "maps_place_id", None)
        ex_lat = getattr(existing, "maps_lat", None)
        ex_lng = getattr(existing, "maps_lng", None)

        same_address_exact = 0.0
        fuzzy_address_sim = 0.0
        maps_location_match = 0.0
        diff_complement = 1.0 if (cand_comp and ex_comp and cand_comp != ex_comp) else 0.0
        same_or_missing_number = (
            not cand_number or not ex_number or cand_number == ex_number
        )

        if not cand_no_addr and not ex_no_addr and cand_number and ex_number and cand_number == ex_number:
            same_cep = bool(cand_cep and ex_cep and cand_cep == ex_cep)
            same_street = bool(cand_street and ex_street and cand_street == ex_street)
            if same_cep or same_street:
                same_address_exact = 1.0
                fuzzy_address_sim = 1.0
                if diff_complement:
                    reasons.append("Mesmo endereço (complemento diferente)")
                else:
                    reasons.append("Mesmo endereço")
            elif street_sims[idx] >= 0.68:
                fuzzy_address_sim = street_sims[idx]
                pct = int(round(fuzzy_address_sim * 100))
                if diff_complement:
                    reasons.append(f"Endereço muito parecido ({pct}%, complemento diferente)")
                else:
                    reasons.append(f"Endereço muito parecido ({pct}%)")

        if not cand_no_addr and not ex_no_addr and same_or_missing_number:
            if cand_place_id and ex_place_id and cand_place_id == ex_place_id:
                maps_location_match = 1.0
                if diff_complement:
                    reasons.append("Mesma localização no Google Maps (complemento diferente)")
                else:
                    reasons.append("Mesma localização no Google Maps")
            elif (
                cand_lat is not None
                and cand_lng is not None
                and ex_lat is not None
                and ex_lng is not None
            ):
                dist_m = haversine_meters(cand_lat, cand_lng, ex_lat, ex_lng)
                if dist_m <= 20.0:
                    maps_location_match = 0.95
                    reasons.append(f"Localização a {int(round(dist_m))}m no Google Maps")
                elif dist_m <= 40.0 and cand_number and ex_number and cand_number == ex_number:
                    maps_location_match = 0.75
                    reasons.append(f"Localização a {int(round(dist_m))}m no Google Maps")

        ex_mother = ex_mothers[idx]
        mother_sim_val = 0.0
        if len(cand_mother) >= 5 and len(ex_mother) >= 5:
            if cand_mother == ex_mother:
                mother_sim_val = 1.0
                reasons.append("Mesmo nome da mãe")
            elif mother_sims[idx] >= 0.72:
                mother_sim_val = mother_sims[idx]
                pct = int(round(mother_sim_val * 100))
                reasons.append(f"Nome da mãe muito parecido ({pct}%)")

        ex_email = (getattr(existing, "email", None) or "").strip().lower()
        same_email = 1.0 if (cand_email and ex_email and cand_email == ex_email) else 0.0
        if same_email:
            reasons.append("Mesmo e-mail")

        same_bairro = bool(cand_bairro and ex_bairro and cand_bairro == ex_bairro)
        name_sim_same_bairro = 0.0
        if same_bairro and name_sims[idx] >= 0.78:
            name_sim_same_bairro = name_sims[idx]
            pct = int(round(name_sim_same_bairro * 100))
            reasons.append(f"Nome muito parecido no mesmo bairro ({pct}%)")

        ex_surname = extract_surname(getattr(existing, "nome", None))
        same_surname_bairro = (
            1.0
            if (cand_surname and ex_surname and cand_surname == ex_surname and same_bairro)
            else 0.0
        )
        if same_surname_bairro:
            reasons.append("Mesmo sobrenome e bairro")

        feature_rows.append(
            [
                same_phone,
                same_address_exact,
                fuzzy_address_sim,
                diff_complement,
                mother_sim_val,
                same_email,
                same_surname_bairro,
                name_sim_same_bairro,
                maps_location_match,
            ]
        )
        reasons_per_record.append(reasons)

    return np.array(feature_rows, dtype=np.float64), reasons_per_record


def evaluate_household_duplicates(
    candidate: Any,
    existing_records: list[Any],
    exclude_id: int | None = None,
) -> DuplicateAssessment:
    """Evaluate household duplicate risk using TF-IDF + Google Maps + LogisticRegression ML."""
    active_records = [
        rec
        for rec in existing_records
        if not (exclude_id is not None and getattr(rec, "id", None) == exclude_id)
        and getattr(rec, "status", None) != "recusado"
    ]

    if not active_records:
        return DuplicateAssessment(score=0, flagged=False, reasons=[], matches=[])

    feature_matrix, reasons_per_record = _extract_features_against_records(
        candidate, active_records
    )
    probabilities = household_classifier.predict_probabilities(feature_matrix)

    matches: list[DuplicateMatch] = []
    for idx, existing in enumerate(active_records):
        reasons = reasons_per_record[idx]
        if not reasons:
            continue
        ml_score = int(round(float(probabilities[idx]) * 100))
        if ml_score >= 30:
            matches.append(
                DuplicateMatch(
                    beneficiary_id=int(getattr(existing, "id", 0)),
                    protocolo=getattr(existing, "protocolo", ""),
                    nome=getattr(existing, "nome", ""),
                    status=getattr(existing, "status", "pendente"),
                    score=ml_score,
                    reasons=reasons,
                )
            )

    matches.sort(key=lambda m: m.score, reverse=True)
    top_score = matches[0].score if matches else 0
    flagged = top_score >= 50
    reasons = [f"{m.protocolo} ({m.nome}): {', '.join(m.reasons)}" for m in matches[:5]]

    return DuplicateAssessment(
        score=top_score,
        flagged=flagged,
        reasons=reasons,
        matches=matches,
    )


def retrain_classifier_from_records(records: list[Any]) -> dict[str, Any]:
    """Retrain the LogisticRegression model from reviewed duplicate alerts in storage."""
    reviewed_features: list[list[float]] = []
    reviewed_labels: list[int] = []

    ordered = sorted(records, key=lambda r: (getattr(r, "created_at", 0), getattr(r, "id", 0)))

    for idx, rec in enumerate(ordered):
        if not getattr(rec, "duplicate_reviewed", False):
            continue
        status = getattr(rec, "status", None)
        if status not in ("recusado", "aprovado", "entregue"):
            continue
        prior = ordered[:idx]
        if not prior:
            continue

        feature_matrix, reasons_list = _extract_features_against_records(rec, prior)
        best_idx = None
        best_signal_count = 0
        for p_idx, reasons in enumerate(reasons_list):
            if len(reasons) > best_signal_count:
                best_signal_count = len(reasons)
                best_idx = p_idx

        if best_idx is not None:
            reviewed_features.append(feature_matrix[best_idx].tolist())
            reviewed_labels.append(1 if status == "recusado" else 0)

    if reviewed_features:
        X_real = np.array(reviewed_features, dtype=np.float64)
        y_real = np.array(reviewed_labels, dtype=np.int64)
    else:
        X_real, y_real = None, None

    return household_classifier.retrain_from_samples(X_real, y_real)
