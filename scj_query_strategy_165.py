"""Planificación determinista de búsquedas jurisprudenciales SCJ."""

import re
import unicodedata

MAX_QUERY_VARIANTS = 5

LEGAL_EXPANSIONS = (
    (("excepciones de procedimiento", "medios de inadmision", "medio de inadmision"),
     ("excepciones de procedimiento", "medios de inadmisión", "Ley 834-78")),
    (
        ("cosas inanimadas", "cosa inanimada", "guarda de la cosa", "guardian de la cosa", "guardian de una cosa"),
        (
            "cosas inanimadas",
            "guarda de la cosa",
            "guardián de la cosa",
            "artículo 1384 del Código Civil",
        ),
    ),
    (
        ("responsabilidad contractual", "incumplimiento contractual"),
        (
            "incumplimiento contractual",
            "responsabilidad contractual",
            "daños y perjuicios contractuales",
        ),
    ),
    (
        ("responsabilidad extracontractual", "responsabilidad delictual"),
        (
            "responsabilidad extracontractual",
            "responsabilidad delictual",
            "artículo 1382 del Código Civil",
        ),
    ),
    (
        ("novacion",),
        ("novación", "extinción de las obligaciones por novación"),
    ),
    (
        ("compensacion de obligaciones", "compensacion de deudas"),
        ("compensación de obligaciones", "compensación de deudas"),
    ),
    (
        ("accion pauliana",),
        ("acción pauliana", "fraude a los derechos del acreedor"),
    ),
    (
        ("accion oblicua",),
        ("acción oblicua", "ejercicio de los derechos del deudor"),
    ),
    (
        ("tutela judicial efectiva",),
        ("tutela judicial efectiva", "debido proceso"),
    ),
)


def fold_text(value):
    return "".join(
        c for c in unicodedata.normalize("NFKD", value.casefold())
        if not unicodedata.combining(c)
    )


# Curated retrieval routes, not findings of applicable law. Unknown or mixed
# issues retain the original search; explicit references always take precedence.
LEGAL_ROUTES = (
    (("cosa inanimada", "cosas inanimadas", "guarda de la cosa"), "cosas inanimadas", "Artículo 1384 del Código Civil", "Código Civil", "1384"),
    (("accion oblicua",), "acción oblicua", "Artículo 1166 del Código Civil", "Código Civil", "1166"),
    (("accion pauliana",), "acción pauliana", "Artículo 1167 del Código Civil", "Código Civil", "1167"),
    (("excepciones de procedimiento", "medios de inadmisión"), "excepciones de procedimiento", "Ley 834-78", "Ley 834-78", ""),
    (("litis sobre derechos registrados",), "litis sobre derechos registrados", "Ley 108-05", "Ley 108-05", ""),
    (("tutela judicial efectiva",), "tutela judicial efectiva", "Artículo 69 de la Constitución", "Constitución", "69"),
    (("despido", "prestaciones laborales"), "despido", "Código de Trabajo", "Código de Trabajo", ""),
    (("debido procedimiento administrativo",), "debido procedimiento administrativo", "Ley 107-13", "Ley 107-13", ""),
    (("medidas de coercion",), "medidas de coerción", "Ley 97-25", "Ley 97-25", ""),
)


def legal_routes(query):
    folded = fold_text(" ".join(query.split()))
    # Do not replace explicit citations, historical questions or comparisons.
    if re.search(r"\b(?:articulos?|arts?\.?|ley|codigo|constitucion|sentencia|comparar|comparacion|historico|historica|anterior|derogado|derogada|vigencia|transitorio|transitoria)\b|\b(?:scj|tc)[/-]", folded) or re.search(r"\b(?:19|20)\d{2}\b", folded):
        return []
    matches = [r for r in LEGAL_ROUTES if any(re.search(r"\b" + re.escape(fold_text(t)) + r"\b", folded) for t in r[0])]
    return [{"search": search, "reference": reference, "title": title, "article": article}
            for _, search, reference, title, article in matches]


def legal_route(query):
    routes = legal_routes(query)
    return routes[0] if len(routes) == 1 else None



def bounded_jurisprudence_query(query, max_length=240):
    """Prepare a bounded search without changing the original legal issue."""
    original = " ".join(query.split())

    if len(original) <= max_length:
        return original

    folded = fold_text(original)
    matches = []

    for triggers, search, reference, title, article in LEGAL_ROUTES:
        if any(
            re.search(r"\b" + re.escape(fold_text(t)) + r"\b", folded)
            for t in triggers
        ):
            if search not in matches:
                matches.append(search)

    # Preserve explicit statutory references when shortening.
    references = re.findall(
        r"\bley\s+(?:num\.?\s*)?\d+(?:-\d+|\s+de\s+\d{4})?",
        folded
    )

    if matches:
        terms = list(dict.fromkeys(matches + references))
        candidate = " ".join(terms)
        if 2 <= len(candidate) <= max_length:
            return candidate

    # Unknown or mixed issues: retain complete words within the budget.
    words = []
    for word in original.split():
        candidate = " ".join(words + [word])
        if len(candidate) > max_length:
            break
        words.append(word)

    return " ".join(words)


def build_scj_query_plan(query):
    from app import canonical_scj_identifier

    original = " ".join(query.split())

    if not 2 <= len(original) <= 240:
        raise ValueError("Consulta fuera de los límites permitidos.")

    identifier = canonical_scj_identifier(original)

    if identifier:
        return {
            "strategy": "EXACT_IDENTIFIER",
            "queries": [identifier],
            "max_queries": 1,
            "legal_relevance_verified": False,
        }

    normalized = fold_text(original)
    variants = [original]
    seen = {normalized}

    for triggers, expansions in LEGAL_EXPANSIONS:
        if not any(
            re.search(r"\b" + re.escape(trigger) + r"\b", normalized)
            for trigger in triggers
        ):
            continue

        for candidate in expansions:
            key = fold_text(candidate)

            if key not in seen:
                seen.add(key)
                variants.append(candidate)

            if len(variants) >= MAX_QUERY_VARIANTS:
                break

        if len(variants) >= MAX_QUERY_VARIANTS:
            break

    return {
        "strategy": "DETERMINISTIC_LEGAL_EXPANSION",
        "queries": variants,
        "max_queries": len(variants),
        "legal_relevance_verified": False,
    }
