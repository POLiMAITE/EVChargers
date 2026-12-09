"""Saneacion de secretos y URLs en errores, logs, summary.json e issues publicos (defensa en profundidad)."""
import os
import re
from urllib.parse import quote, quote_plus

SENSITIVE_QUERY_RE = re.compile(
    r"([?&](?:servicekey|api_key|apikey|key|token|secret|password|auth|access_token)=)([^&\s'\"<>]+)",
    re.IGNORECASE,
)
KNOWN_PREFIX_RE = re.compile(r"\b(?:hf_|ghp_|gho_|github_pat_)[A-Za-z0-9_]{8,}\b")
EXPLICIT_SECRET_VARS = frozenset({
    "HF_TOKEN", "HF_TOKEN_READ", "HF_LEASE_TOKEN",
    "REVE_API_KEY", "REVE_API_KEY_2", "REVE_API_KEY_3",
    "KR_API_KEY", "NOBIL_API_KEY", "ENTSOE_TOKEN", "AT_ECONTROL_API_KEY", "AT_ECONTROL_KEY",
    "PL_EIPA_TOKEN", "GITHUB_TOKEN", "GH_TOKEN",
})


def _registered_secrets() -> list[str]:
    vals: set[str] = set()
    for name, val in os.environ.items():
        if not val or len(val) < 6:
            continue
        if name in EXPLICIT_SECRET_VARS or (name.startswith("UK_") and name.endswith("_TOKEN")):
            vals.add(val)
            q1 = quote(val, safe="")
            q2 = quote_plus(val)
            if len(q1) >= 6:
                vals.add(q1)
            if len(q2) >= 6:
                vals.add(q2)
    return sorted(vals, key=len, reverse=True)


def sanitize_text(text: str | None) -> str:
    """Enmascara parametros sensibles de URL y valores exactos/URL-encoded de secretos registrados."""
    if not text:
        return "" if text == "" else ""
    out = SENSITIVE_QUERY_RE.sub(r"\1***", str(text))
    out = KNOWN_PREFIX_RE.sub("***", out)
    for sec in _registered_secrets():
        if sec in out:
            out = out.replace(sec, "***")
    return out


def sanitize_markdown_cell(text: str | None) -> str:
    """Sanea secretos y neutraliza menciones @usuario, pipes y backticks para celdas Markdown en issues publicos."""
    out = sanitize_text(text).replace("\r", " ").replace("\n", " ")
    out = out.replace("|", "/").replace("`", "'")
    return re.sub(r"@(?=[A-Za-z0-9_-])", "@\u200b", out)
