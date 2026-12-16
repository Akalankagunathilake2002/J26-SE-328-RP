import hashlib
import json
import re
import unicodedata

_DASH_TRANSLATION = str.maketrans(
    {
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2015": "-",
        "\u2212": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u2032": "'",
        "\u201c": '"',
        "\u201d": '"',
    }
)
_LEADING_BULLET_RE = re.compile(r"^(?:[•·▪◦‣]+|[-*]+\s+)")
_TRAILING_DELIM_RE = re.compile(r"[,;:!?]+$")
_WRAPPER_PAIRS = (("(", ")"), ("[", "]"), ('"', '"'), ("'", "'"))
_SLASH_SPACE_RE = re.compile(r"\s*/\s*")
_HYPHEN_SPACE_RE = re.compile(r"\s*-\s*")
_AMP_RE = re.compile(r"\s*&\s*")
_AND_WORD_RE = re.compile(r"\band\b")
_JS_VARIANT_RE = re.compile(r"^([a-z0-9][a-z0-9_-]{2,}?)(?:[\s.]?js)$")


def normalize_name(value: str) -> str:
    """Standardize text by stripping format chars, normalizing unicode/dashes, casefolding, and collapsing whitespace."""
    cleaned = "".join(ch for ch in value if unicodedata.category(ch) != "Cf")
    normalized = unicodedata.normalize("NFKC", cleaned).translate(_DASH_TRANSLATION)
    return " ".join(normalized.casefold().split())


def strip_safe_wrappers(norm_text: str) -> str:
    """Strip outer list bullets, quotes/brackets, and trailing delimiters without altering core symbols."""
    text = norm_text
    changed = True
    while changed and text:
        changed = False
        new_text = _LEADING_BULLET_RE.sub("", text).strip()
        new_text = _TRAILING_DELIM_RE.sub("", new_text).strip()
        for left, right in _WRAPPER_PAIRS:
            if len(new_text) >= 2 and new_text.startswith(left) and new_text.endswith(right):
                inner = new_text[len(left) : len(new_text) - len(right)].strip()
                if inner:
                    new_text = inner
        if new_text != text:
            text = new_text
            changed = True
    return text


def _expand_safe_variants(norm_text: str) -> list[str]:
    candidates: list[str] = []

    sep_norm = " ".join(_HYPHEN_SPACE_RE.sub("-", _SLASH_SPACE_RE.sub("/", norm_text)).split())
    if sep_norm and sep_norm != norm_text:
        candidates.append(sep_norm)

    for base in (norm_text, sep_norm):
        if not base:
            continue
        if "&" in base:
            and_form = " ".join(_AMP_RE.sub(" and ", base).split())
            if and_form != base:
                candidates.append(and_form)
        if _AND_WORD_RE.search(base):
            amp_form = " ".join(_AND_WORD_RE.sub("&", base).split())
            if amp_form != base:
                candidates.append(amp_form)

    for base in (norm_text, sep_norm):
        if not base:
            continue
        js_match = _JS_VARIANT_RE.match(base)
        if js_match:
            stem = js_match.group(1)
            # Keep the .js/js suffix intact so Node.js never collapses into bare Node.
            for form in (f"{stem}.js", f"{stem} js", f"{stem}js"):
                if form != base:
                    candidates.append(form)

    return candidates


def lexical_lookup_variants(value: str) -> list[str]:
    """Return ordered conservative lookup variants without altering technical symbols or versions."""
    primary = normalize_name(value)
    if not primary:
        return []

    variants: list[str] = []
    unwrapped = strip_safe_wrappers(primary)
    if unwrapped and unwrapped != primary:
        variants.append(unwrapped)

    bases = [primary] + ([unwrapped] if unwrapped and unwrapped != primary else [])
    for base in bases:
        variants.extend(_expand_safe_variants(base))

    seen = {primary}
    deduped: list[str] = []
    for candidate in variants:
        if candidate and candidate not in seen:
            seen.add(candidate)
            deduped.append(candidate)
    return deduped


def construct_embedding_text(preferred_name: str, description: str | None) -> str:
    """Format canonical skill text identically across SSKS and C03."""
    clean_name = (preferred_name or "").strip()
    clean_desc = (description or "").strip()
    if clean_desc:
        return f"{clean_name}. {clean_desc}"
    return clean_name


def compute_text_hash(text: str) -> str:
    """Return SHA-256 hex digest of exact embedding input text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_skill_embedding_hash(preferred_name: str, description: str | None) -> str:
    """Compute SHA-256 hex digest directly from canonical skill name and description."""
    return compute_text_hash(construct_embedding_text(preferred_name, description))


def compute_candidate_analysis_content_hash(
    *,
    entity_type: str,
    submitted_name: str,
    description: str | None = None,
    proposed_skill_type: str | None = None,
    proposed_skill_nature: str | None = None,
    proposed_domain_ids: list[str] | None = None,
    submission_context: str | None = None,
) -> str:
    """Compute deterministic SHA-256 hash of candidate fields that affect AI analysis."""
    payload = {
        "entity_type": entity_type.strip().upper(),
        "submitted_name": normalize_name(submitted_name),
        "description": (description or "").strip() or None,
        "proposed_skill_type": proposed_skill_type,
        "proposed_skill_nature": proposed_skill_nature,
        "proposed_domain_ids": sorted(set(proposed_domain_ids or [])),
        "submission_context": (submission_context or "").strip() or None,
    }
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return compute_text_hash(serialized)


def compute_candidate_relationship_analysis_content_hash(
    *,
    source_skill_id: str,
    target_skill_id: str,
    proposed_relationship_type: str,
    evidence_description: str | None = None,
    review_note: str | None = None,
) -> str:
    """Compute deterministic SHA-256 hash of candidate relationship fields that affect AI analysis."""
    payload = {
        "source_skill_id": source_skill_id.strip(),
        "target_skill_id": target_skill_id.strip(),
        "proposed_relationship_type": proposed_relationship_type.strip().upper(),
        "evidence_description": (evidence_description or "").strip() or None,
        "review_note": (review_note or "").strip() or None,
    }
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return compute_text_hash(serialized)
