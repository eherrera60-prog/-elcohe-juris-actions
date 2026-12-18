
"""Clasificación conservadora del origen de fundamentos candidatos."""

def classify_reasoning_origin(unit):
    attribution = unit.get("attribution") or ""
    indicators = unit.get("attribution_indicators") or []

    if attribution.startswith("LOWER_COURT"):
        origin = "LOWER_COURT_QUOTATION"
    elif attribution.startswith("PARTY_ARGUMENT"):
        origin = "PARTY_ARGUMENT"
    elif attribution.startswith("NON_DECIDING"):
        origin = "NON_DECIDING_SECTION"
    elif attribution.startswith("CITED_PRECEDENT"):
        origin = "CITED_PRECEDENT"
    else:
        origin = "UNDETERMINED"

    return {
        "reasoning_origin": origin,
        "origin_review_required": True,
        "origin_classification_indicators": list(indicators),
        "origin_verified": False,
    }


def classify_contextual_origin(unit):
    """Refina la atribución sin certificar autoría judicial."""
    import re

    text = " ".join((unit.get("text") or "").split())
    normalized = text.lower()
    if re.fullmatch(
        r"\d+(?:\.\d+)*\.[a-z]",
        str(unit.get("foundation_number") or "")
    ):
        normalized = re.sub(
            r"^\s*[a-z]\.\s+", "", normalized
        )

    normalized = re.sub(
        r"^\s*\d{1,3}\s*[).]\s*",
        "",
        normalized
    )

    base = classify_reasoning_origin(unit)
    indicators = list(base["origin_classification_indicators"])

    rules = [
        (
            r"^procede examinar reunidos.*medios de casaci[oó]n",
            "PARTY_ARGUMENT",
            "cassation_arguments_introduction",
        ),
        (
            r"^en defensa de la sentencia atacada.*recurrido sostiene",
            "PARTY_ARGUMENT",
            "respondent_arguments",
        ),
        (
            r"^el contrato de seguros est[aá] definido.*ley",
            "STATUTORY_QUOTATION",
            "explicit_statutory_definition",
        ),
        (
            r"^la alzada para acoger.*indic[oó].*siguiente",
            "LOWER_COURT_QUOTATION",
            "explicit_lower_court_reasoning",
        ),
    ]

    for pattern, origin, indicator in rules:
        if re.search(pattern, normalized, re.I):
            base["reasoning_origin"] = origin
            base["origin_classification_indicators"] = (
                [x for x in indicators
                 if x != "within_lower_court_quotation_scope"]
                + [indicator]
            )
            break

    if re.search(
        r"\b(?:precedentes?|jurisprudencia|cita(?:da|do|das|dos)?\s+"
        r"(?:una\s+)?sentencia)\b",
        normalized,
        re.I,
    ):
        base["origin_classification_indicators"] = list(dict.fromkeys(
            base["origin_classification_indicators"]
            + ["explicit_precedent_reference"]
        ))
        if base["reasoning_origin"] == "UNDETERMINED":
            base["reasoning_origin"] = "CITED_PRECEDENT_OR_MIXED_REVIEW"

    base["origin_verified"] = False
    base["origin_review_required"] = True

    from reasoning_scope_165 import historical_origin

    historical = historical_origin(unit.get("text", ""))

    if historical and base["reasoning_origin"] == "UNDETERMINED":
        base["reasoning_origin"] = historical
        base["origin_classification_indicators"].append(
            "historical_contextual_marker"
        )

    return refine_reasoning_origin(unit, base)


def refine_reasoning_origin(unit, base):
    """Clasificacion contextual preliminar; nunca certifica autoria."""
    import re
    import unicodedata

    text = " ".join((unit.get("text") or "").split())
    text = "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(c)
    )
    text = re.sub(
        r"^\s*\d+(?:\.\d+)*[.)]?\s*", "", text
    )

    if re.fullmatch(
        r"\d+(?:\.\d+)*\.[a-z]",
        str(unit.get("foundation_number") or "")
    ):
        text = re.sub(r"^\s*[a-z]\.\s+", "", text)

    attribution = unit.get("attribution") or ""
    result = dict(base)
    indicators = list(
        result.get("origin_classification_indicators", [])
    )

    rules = (
        (
            r"^(?:la parte |el |la )?"
            r"(?:recurrente|recurrido|recurrida|demandante|demandado)"
            r"\s+(?:alega|sostiene|aduce|argumenta|afirma|expone)\b",
            "PARTY_ARGUMENT",
            "explicit_party_argument",
        ),
        (
            r"^(?:la corte a-qua|la corte de apelacion|"
            r"el tribunal a-quo|la alzada)"
            r"\s+(?:considero|establecio|razono|expreso|"
            r"indico|sostuvo|determino)\b",
            "LOWER_COURT_QUOTATION",
            "explicit_lower_court_attribution",
        ),
        (
            r"^(?:antecedentes|sintesis del conflicto|"
            r"relacion de hechos|hechos probados)\b",
            "FACTUAL_BACKGROUND",
            "explicit_background_heading",
        ),
        (
            r"^(?:falla|decide|resuelve)\s*:",
            "OPERATIVE_PART",
            "explicit_dispositive_marker",
        ),
    )

    if result.get("reasoning_origin") == "UNDETERMINED":
        for pattern, category, indicator in rules:
            if re.search(pattern, text):
                result["reasoning_origin"] = category
                indicators.append(indicator)
                break

    official_precedent_reference = bool(re.search(
        r"\b(?:tc/\d{4}/\d{2}|"
        r"scj-[a-z]{2,4}-\d{2}-\d+)\b",
        text,
    ))

    if official_precedent_reference:
        indicators.append("official_precedent_number_reference")

    positive_attribution = (
        attribution == "POSSIBLE_JUDICIAL_REASONING_REVIEW"
    )

    judicial_marker = bool(re.search(
        r"^(?:(?:esta|este|la presente|el presente|el|la)\s+"
        r"(?:sala|suprema corte de justicia|"
        r"tribunal constitucional|tribunal|corte de casacion)"
        r"\s+(?:considera|estima|entiende|"
        r"advierte|comprueba|determina|concluye|"
        r"constata|observa|verifica)|"
        r"considerando,?\s+que\s+esta\s+sala)\b",
        text,
    ))

    mixed_source = bool(re.search(
        r"\b(?:segun sostiene|segun alega|"
        r"la recurrente sostiene|el recurrente sostiene|"
        r"la corte a-qua expreso|"
        r"la alzada considero)\b",
        text,
    ))

    if (
        result.get("reasoning_origin") == "UNDETERMINED"
        and positive_attribution
        and judicial_marker
        and not official_precedent_reference
        and not mixed_source
        and "explicit_precedent_reference" not in indicators
    ):
        result["reasoning_origin"] = (
            "POSSIBLE_DECIDING_COURT_REASONING"
        )
        indicators.append("explicit_judicial_voice")

    if (
        result.get("reasoning_origin") == "UNDETERMINED"
        and positive_attribution
        and not mixed_source
        and not official_precedent_reference
        and "explicit_precedent_reference" not in indicators
        and re.match(
            r"^considerando,?\s+que,?\s+"
            r"(?:segun lo verificado en el analisis "
            r"de la sentencia recurrida,?\s+)?"
            r"esta suprema corte de justicia"
            r"(?:,?\s+como corte de casacion,?)?"
            r"\s+(?:entiende|considera|estima|comprueba)\b",
            text,
        )
    ):
        result["reasoning_origin"] = (
            "POSSIBLE_DECIDING_COURT_REASONING"
        )
        indicators.append("historical_explicit_judicial_voice")

    if mixed_source:
        indicators.append("mixed_source_review_required")

    # Diferenciar transcripciones y planteamientos preliminares
    # dentro de los fundamentos del Tribunal Constitucional.
    if re.fullmatch(
        r"\d+(?:\.\d+)*\.[a-z]",
        str(unit.get("foundation_number") or "")
    ):
        if re.search(
            r"\bla sentencia\b.{0,160}"
            r"\b(?:decidio|dispuso|resolvio)\b"
            r".{0,45}:",
            text,
        ):
            result["reasoning_origin"] = "LOWER_COURT_QUOTATION"
            indicators.append("quoted_external_judicial_dispositive")

        elif re.search(
            r"\b(?:el|la parte) recurrente "
            r"(?:plantea|alega|sostiene|expone|indica)\b",
            text,
        ):
            result["reasoning_origin"] = "PARTY_ARGUMENT"
            indicators.append("reported_party_submission")

        elif (
            result.get("reasoning_origin") == "UNDETERMINED"
            and re.search(
                r"\b(?:resulta pertinente|"
                r"corresponde|procede|es necesario)"
                r".{0,90}\b(?:verificar|determinar|examinar)\b",
                text,
            )
            and re.search(
                r"\b(?:de ser asi|por una parte|"
                r"por otra parte|primer aspecto|segundo aspecto)\b",
                text,
            )
        ):
            indicators.append("preliminary_issue_delimitation")


    result["origin_classification_indicators"] = list(
        dict.fromkeys(indicators)
    )
    result["origin_verified"] = False
    result["origin_review_required"] = True

    return result
