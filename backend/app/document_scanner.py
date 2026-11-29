import base64
import re
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.config import settings
from app.dedup import normalize_text
from app.schemas import only_digits, validate_cpf

MAX_SCAN_FILES = 5
MAX_SCAN_TOTAL_BYTES = 10 * 1024 * 1024  # 10 MB

_OCR_DIGIT_TRANS = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "S": "5", "B": "8"})

_CORE_LABELS: dict[str, tuple[str, ...]] = {
    "nome": (
        "nome completo",
        "nome do beneficiario",
        "nome do titular",
        "beneficiario",
        "responsavel familiar",
        "responsavel",
        "titular",
        "nome",
    ),
    "nome_mae": (
        "nome da mae",
        "mae",
        "filiacao materna",
        "genitora",
        "filiacao",
    ),
    "cpf": ("cpf", "c p f", "documento cpf"),
    "telefone": ("telefone", "celular", "whatsapp", "whats", "zap", "fone", "contato"),
    "email": ("e mail", "email", "correio eletronico"),
    "endereco_cep": ("cep", "codigo postal"),
    "endereco_rua": ("endereco", "logradouro", "rua", "avenida", "av", "travessa"),
    "endereco_numero": ("numero", "num", "nº", "n°"),
    "endereco_bairro": ("bairro", "vila", "jardim", "comunidade", "setor"),
    "endereco_complemento": ("complemento", "apto", "apartamento", "casa", "bloco", "lote", "quadra"),
    "observacoes": ("observacoes", "observacao", "obs", "ponto de referencia", "referencia"),
}

_CHECKED_PATTERN = re.compile(r"(?:\[\s*[xXvV]\s*\]|\(\s*[xXvV]\s*\)|☑|✓|✔)\s*([^\[(\n]{2,60})")
_EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
_CEP_PATTERN = re.compile(r"\b(\d{5})[-\s.]?(\d{3})\b")
_PHONE_PATTERN = re.compile(r"(?:\+?55\s*)?(?:\(?\d{2}\)?\s*)?(?:9\s*)?\d{4}[-\s.]?\d{4}\b")


@dataclass
class ScannedCandidate:
    nome: str | None = None
    nome_mae: str | None = None
    cpf: str | None = None
    telefone: str | None = None
    email: str | None = None
    endereco_cep: str | None = None
    endereco_rua: str | None = None
    endereco_numero: str | None = None
    endereco_bairro: str | None = None
    endereco_complemento: str | None = None
    observacoes: str | None = None
    dados_extras: dict[str, str] = field(default_factory=dict)


@dataclass
class ScanDocumentResult:
    raw_text: str
    confidence: float
    pages_processed: int
    primary: ScannedCandidate
    candidates: list[ScannedCandidate]
    warnings: list[str] = field(default_factory=list)


class ScannerConfigurationError(RuntimeError):
    """Raised when Cloud Vision API key is missing or rejected."""


def _reconstruct_word_text(word: dict[str, Any]) -> str:
    symbols = word.get("symbols", [])
    parts: list[str] = []
    for sym in symbols:
        parts.append(str(sym.get("text", "")))
        break_type = sym.get("property", {}).get("detectedBreak", {}).get("type")
        if break_type in ("SPACE", "SURE_SPACE"):
            parts.append(" ")
    return "".join(parts).strip()


def reconstruct_visual_lines(pages_data: list[dict[str, Any]]) -> tuple[list[str], float]:
    """Reconstruct column-aware reading segments from Cloud Vision page geometry."""
    words_info: list[tuple[float, float, float, float, str]] = []
    confidences: list[float] = []

    for page in pages_data:
        for block in page.get("blocks", []):
            for para in block.get("paragraphs", []):
                for word in para.get("words", []):
                    text = _reconstruct_word_text(word)
                    if not text:
                        continue
                    conf = word.get("confidence")
                    if isinstance(conf, (int, float)):
                        confidences.append(float(conf))
                    vertices = word.get("boundingBox", {}).get("vertices", [])
                    xs = [float(v.get("x", 0)) for v in vertices] or [0.0]
                    ys = [float(v.get("y", 0)) for v in vertices] or [0.0]
                    x_min, x_max = min(xs), max(xs)
                    y_min, y_max = min(ys), max(ys)
                    height = max(8.0, y_max - y_min)
                    y_center = (y_min + y_max) / 2.0
                    words_info.append((y_center, x_min, x_max, height, text))

    if not words_info:
        avg_conf = round((sum(confidences) / len(confidences)) * 100, 1) if confidences else 0.0
        return [], avg_conf

    words_info.sort(key=lambda w: (w[0], w[1]))
    lines: list[list[tuple[float, float, float, float, str]]] = []

    for word in words_info:
        if not lines:
            lines.append([word])
            continue
        last_line = lines[-1]
        avg_y = sum(w[0] for w in last_line) / len(last_line)
        avg_h = sum(w[3] for w in last_line) / len(last_line)
        if abs(word[0] - avg_y) <= max(6.0, 0.55 * avg_h):
            last_line.append(word)
        else:
            lines.append([word])

    segments: list[str] = []
    for line in lines:
        line.sort(key=lambda w: w[1])
        avg_h = sum(w[3] for w in line) / len(line)
        col_gap = max(20.0, 2.2 * avg_h)
        current_tokens: list[str] = [line[0][4]]
        prev_x_max = line[0][2]

        for w in line[1:]:
            if (w[1] - prev_x_max) > col_gap:
                seg = " ".join(current_tokens).strip()
                if seg:
                    segments.append(seg)
                current_tokens = [w[4]]
            else:
                current_tokens.append(w[4])
            prev_x_max = max(prev_x_max, w[2])

        seg = " ".join(current_tokens).strip()
        if seg:
            segments.append(seg)

    avg_conf = round((sum(confidences) / len(confidences)) * 100, 1) if confidences else 85.0
    return segments, avg_conf


def _try_valid_cpf(raw: str) -> str | None:
    cleaned = raw.translate(_OCR_DIGIT_TRANS)
    digits = only_digits(cleaned)
    if len(digits) != 11:
        return None
    try:
        return validate_cpf(digits)
    except ValueError:
        return None


def _find_all_valid_cpfs(text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    # Match formatted or raw 11-digit candidates including common OCR character lookalikes
    pattern = re.compile(r"\b[0-9OoIlSB]{3}[.\s-]?[0-9OoIlSB]{3}[.\s-]?[0-9OoIlSB]{3}[-\s.]?[0-9OoIlSB]{2}\b")
    for match in pattern.finditer(text):
        cpf = _try_valid_cpf(match.group(0))
        if cpf and cpf not in seen:
            seen.add(cpf)
            found.append(cpf)
    return found


def _split_address_line(value: str, target: ScannedCandidate) -> None:
    """Decompose combined street/number/complement/neighborhood strings."""
    cleaned = " ".join(value.strip().split())
    if not cleaned:
        return

    cep_m = _CEP_PATTERN.search(cleaned)
    if cep_m and not target.endereco_cep:
        target.endereco_cep = f"{cep_m.group(1)}{cep_m.group(2)}"
        cleaned = cleaned.replace(cep_m.group(0), "").strip(" ,-")

    bairro_part = None
    if " - " in cleaned:
        head, tail = cleaned.rsplit(" - ", 1)
        if len(tail.strip()) >= 2:
            cleaned = head.strip()
            bairro_part = tail.strip()

    parts = [p.strip() for p in cleaned.split(",") if p.strip()]
    if parts:
        if not target.endereco_rua:
            target.endereco_rua = parts[0]
        if len(parts) >= 2:
            num_match = re.search(r"(?:n[º°o.]*\s*)?(\d+[a-zA-Z]?|s/?n)\b", parts[1], re.IGNORECASE)
            if num_match and not target.endereco_numero:
                target.endereco_numero = num_match.group(1).upper()
                leftover = parts[1].replace(num_match.group(0), "").strip(" -")
                if leftover and not target.endereco_complemento:
                    target.endereco_complemento = leftover
            elif not target.endereco_complemento:
                target.endereco_complemento = parts[1]
        if len(parts) >= 3 and not target.endereco_complemento:
            target.endereco_complemento = ", ".join(parts[2:])

    if bairro_part and not target.endereco_bairro:
        target.endereco_bairro = bairro_part


def _match_core_field(norm_label: str) -> str | None:
    best_field: str | None = None
    best_len = -1
    for field_name, aliases in _CORE_LABELS.items():
        for alias in aliases:
            if norm_label == alias or norm_label.startswith(f"{alias} "):
                if len(alias) > best_len:
                    best_len = len(alias)
                    best_field = field_name
    return best_field


def parse_scanned_segments(segments: list[str], raw_text: str) -> ScannedCandidate:
    """Parse dense sheet segments into core fields + up to 60 extra key-value fields."""
    candidate = ScannedCandidate()
    checked_items: list[str] = []

    for seg in segments:
        line = " ".join(seg.strip().split())
        if not line:
            continue

        for chk in _CHECKED_PATTERN.finditer(line):
            checked_val = chk.group(1).strip(" :-;,.")
            if checked_val and checked_val not in checked_items:
                checked_items.append(checked_val)

        if ":" in line:
            label_raw, val_raw = line.split(":", 1)
            label = label_raw.strip(" -•*")
            val = val_raw.strip()
            norm_label = normalize_text(label)
            if not norm_label or not val or len(label) > 60:
                continue

            core_field = _match_core_field(norm_label)
            if core_field == "cpf":
                cpf_val = _try_valid_cpf(val)
                if cpf_val and not candidate.cpf:
                    candidate.cpf = cpf_val
                continue
            if core_field == "telefone":
                digits = only_digits(val.translate(_OCR_DIGIT_TRANS))
                if digits.startswith("55") and len(digits) in (12, 13):
                    digits = digits[2:]
                if len(digits) in (10, 11) and not candidate.telefone:
                    candidate.telefone = digits
                continue
            if core_field == "email":
                email_m = _EMAIL_PATTERN.search(val)
                if email_m and not candidate.email:
                    candidate.email = email_m.group(0).lower()
                continue
            if core_field == "endereco_cep":
                cep_d = only_digits(val.translate(_OCR_DIGIT_TRANS))
                if len(cep_d) == 8 and not candidate.endereco_cep:
                    candidate.endereco_cep = cep_d
                continue
            if core_field == "endereco_rua":
                if "," in val or " - " in val:
                    _split_address_line(val, candidate)
                elif not candidate.endereco_rua:
                    candidate.endereco_rua = val
                continue
            if core_field in (
                "nome",
                "nome_mae",
                "endereco_numero",
                "endereco_bairro",
                "endereco_complemento",
                "observacoes",
            ):
                if not getattr(candidate, core_field):
                    setattr(candidate, core_field, val)
                continue

            # Store every additional dense sheet field (RG, NIS, Moradores, Renda, etc.)
            if len(candidate.dados_extras) < 60 and label not in candidate.dados_extras:
                candidate.dados_extras[label[:80]] = val[:240]

    # Fallbacks across raw text for unlabeled CPF, phone, email, CEP
    if not candidate.cpf:
        cpfs = _find_all_valid_cpfs(raw_text)
        if cpfs:
            candidate.cpf = cpfs[0]

    if not candidate.email:
        email_m = _EMAIL_PATTERN.search(raw_text)
        if email_m:
            candidate.email = email_m.group(0).lower()

    if not candidate.telefone:
        for pm in _PHONE_PATTERN.finditer(raw_text):
            d = only_digits(pm.group(0))
            if d.startswith("55") and len(d) in (12, 13):
                d = d[2:]
            if len(d) in (10, 11):
                candidate.telefone = d
                break

    if not candidate.endereco_cep:
        cep_m = _CEP_PATTERN.search(raw_text)
        if cep_m:
            candidate.endereco_cep = f"{cep_m.group(1)}{cep_m.group(2)}"

    if checked_items:
        candidate.dados_extras["Opções marcadas"] = ", ".join(checked_items)[:240]

    return candidate


def _split_multi_person_candidates(segments: list[str], raw_text: str) -> list[ScannedCandidate]:
    """If a sheet contains multiple CPFs (batch list), extract one candidate per person block."""
    cpfs = _find_all_valid_cpfs(raw_text)
    if len(cpfs) <= 1:
        return [parse_scanned_segments(segments, raw_text)]

    # Group segments around lines containing each distinct CPF
    cpf_indices: list[tuple[int, str]] = []
    for idx, seg in enumerate(segments):
        for cpf in _find_all_valid_cpfs(seg):
            if all(existing_cpf != cpf for _, existing_cpf in cpf_indices):
                cpf_indices.append((idx, cpf))

    if len(cpf_indices) <= 1:
        return [parse_scanned_segments(segments, raw_text)]

    candidates: list[ScannedCandidate] = []
    for pos, (start_idx, cpf) in enumerate(cpf_indices):
        window_start = max(0, start_idx - 2) if pos == 0 else cpf_indices[pos - 1][0] + 1
        window_end = cpf_indices[pos + 1][0] if pos + 1 < len(cpf_indices) else len(segments)
        chunk = segments[window_start:window_end]
        chunk_text = "\n".join(chunk)
        cand = parse_scanned_segments(chunk, chunk_text)
        cand.cpf = cpf
        candidates.append(cand)
    return candidates


def _call_vision_for_file(content_type: str, data: bytes) -> tuple[list[str], str, float, int]:
    """Call Google Cloud Vision DOCUMENT_TEXT_DETECTION for an image or PDF."""
    if not settings.google_api_key:
        raise ScannerConfigurationError(
            "GOOGLE_API_KEY não configurado para o scanner Cloud Vision."
        )

    b64 = base64.b64encode(data).decode("ascii")
    with httpx.Client(timeout=20.0) as client:
        if content_type == "application/pdf":
            res = client.post(
                "https://vision.googleapis.com/v1/files:annotate",
                params={"key": settings.google_api_key},
                json={
                    "requests": [
                        {
                            "inputConfig": {"content": b64, "mimeType": "application/pdf"},
                            "features": [{"type": "DOCUMENT_TEXT_DETECTION"}],
                            "imageContext": {"languageHints": ["pt"]},
                            "pages": [1, 2, 3, 4, 5],
                        }
                    ]
                },
            )
            if res.status_code != 200:
                raise ScannerConfigurationError(f"Cloud Vision PDF erro HTTP {res.status_code}.")
            outer = res.json().get("responses", [{}])[0]
            page_responses = outer.get("responses", [])
        else:
            res = client.post(
                "https://vision.googleapis.com/v1/images:annotate",
                params={"key": settings.google_api_key},
                json={
                    "requests": [
                        {
                            "image": {"content": b64},
                            "features": [{"type": "DOCUMENT_TEXT_DETECTION"}],
                            "imageContext": {"languageHints": ["pt"]},
                        }
                    ]
                },
            )
            if res.status_code != 200:
                raise ScannerConfigurationError(f"Cloud Vision imagem erro HTTP {res.status_code}.")
            page_responses = res.json().get("responses", [])

    all_segments: list[str] = []
    raw_texts: list[str] = []
    confs: list[float] = []
    pages_count = 0

    for resp in page_responses:
        if "error" in resp:
            raise ScannerConfigurationError(str(resp["error"].get("message", "Erro no OCR.")))
        ann = resp.get("fullTextAnnotation", {})
        text = ann.get("text", "")
        if text:
            raw_texts.append(text)
        pages = ann.get("pages", [])
        pages_count += max(1, len(pages)) if (pages or text) else 0
        segs, conf = reconstruct_visual_lines(pages)
        if not segs and text:
            segs = [line.strip() for line in text.splitlines() if line.strip()]
        all_segments.extend(segs)
        if conf > 0:
            confs.append(conf)

    avg_conf = round(sum(confs) / len(confs), 1) if confs else 0.0
    return all_segments, "\n".join(raw_texts), avg_conf, pages_count


def scan_documents(files: list[tuple[str, str, bytes]]) -> ScanDocumentResult:
    """Run Cloud Vision DOCUMENT_TEXT_DETECTION across uploaded pages and parse fields."""
    all_segments: list[str] = []
    raw_texts: list[str] = []
    confs: list[float] = []
    total_pages = 0

    for _, content_type, data in files:
        segs, raw, conf, pages = _call_vision_for_file(content_type, data)
        all_segments.extend(segs)
        if raw:
            raw_texts.append(raw)
        if conf > 0:
            confs.append(conf)
        total_pages += pages

    full_raw = "\n".join(raw_texts)
    avg_conf = round(sum(confs) / len(confs), 1) if confs else 0.0
    candidates = _split_multi_person_candidates(all_segments, full_raw)
    primary = candidates[0] if candidates else ScannedCandidate()

    warnings: list[str] = []
    if not full_raw.strip():
        warnings.append("Nenhum texto legível foi encontrado na imagem/documento.")
    elif avg_conf and avg_conf < 65:
        warnings.append("Leitura com baixa nitidez. Confira os dados extraídos antes de salvar.")

    return ScanDocumentResult(
        raw_text=full_raw,
        confidence=avg_conf,
        pages_processed=total_pages or len(files),
        primary=primary,
        candidates=candidates,
        warnings=warnings,
    )
