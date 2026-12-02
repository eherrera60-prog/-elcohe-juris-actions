"""Planificación determinista de búsquedas jurisprudenciales SCJ."""

import re
import unicodedata

MAX_QUERY_VARIANTS = 5

LEGAL_EXPANSIONS = (
    (
        ("cosas inanimadas", "guarda de la cosa", "guardian de la cosa"),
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
