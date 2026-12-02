
"""Clasificacion analitica conservadora; preserva la evidencia literal."""

import re
import unicodedata


def analytical_text(text):
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(
        c for c in text.casefold()
        if not unicodedata.combining(c)
    )
    text = " ".join(text.split())
    text = re.sub(r"\btranscendencia\b", "trascendencia", text)
    return text


def reasoning_scope(text):
    value = analytical_text(text)

    if re.search(
        r"\b(?:admisibilidad|inadmisibilidad|"
        r"especial trascendencia|relevancia constitucional|"
        r"recurso resulta admisible|"
        r"requisitos de los literales|"
        r"plazo para interponer el recurso|"
        r"plazo de interposicion del recurso|"
        r"requisitos del articulo 53[.]3)\b",
        value,
    ):
        return "ADMISSIBILITY_REVIEW"

    if re.match(
        r"^\s*(?:\d+(?:\.\d+)*[.)]?\s*)?"
        r"(?:competencia\b|este tribunal es competente\b|"
        r"esta sala es competente\b)",
        value,
    ):
        return "JURISDICTION_REVIEW"

    return "SUBSTANTIVE_OR_UNDETERMINED"


def historical_origin(text):
    value = analytical_text(text)

    value = re.sub(
        r"^\s*\d+(?:\.\d+)*[.)]?\s*", "", value
    )

    value = re.sub(
        r"^considerando\s*,?\s*que\s*,?\s*", "", value
    )

    if re.search(
        r"^(?:en su unico medio de casacion\s+)?"
        r"(?:la parte recurrente|los recurrentes|"
        r"el recurrente|la recurrente)"
        r".{0,100}\b(?:plantea|plantean|sostiene|"
        r"sostienen|alega|alegan|aduce|aducen)\b",
        value,
    ):
        return "PARTY_ARGUMENT"

    if re.search(
        r"^(?:en lo relativo|con respecto|"
        r"en cuanto|la corte|la alzada)"
        r".{0,180}\b(?:la corte a[- ]qua|"
        r"la alzada|la corte de apelacion)"
        r".{0,40}\b(?:expreso|estimo|considero|"
        r"indico|establecio)\b",
        value,
    ):
        return "LOWER_COURT_QUOTATION"

    if re.search(
        r"\bfinalizan los razonamientos de (?:la )?corte\b",
        value,
    ):
        return "LOWER_COURT_QUOTATION"

    if re.match(
        r"^la sentencia impugnada y la documentacion"
        r".{0,100}\bpone de relieve\b",
        value,
    ):
        return "FACTUAL_BACKGROUND"

    return None
