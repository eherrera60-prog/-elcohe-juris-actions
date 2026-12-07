
import asyncio
import legal_engine_165 as engine

def test_adversarial_blocks_external_search(monkeypatch):
    calls = []

    def fake_context(query, mode, actor, limit):
        return {
            "mode": mode,
            "knowledge": {"items": []},
            "normative_evidence": {"items": []},
            "jurisprudential_evidence": {"items": []}
        }

    async def external(*args, **kwargs):
        calls.append(args)
        return {
            "candidates": [],
            "external_search_executed": True
        }

    monkeypatch.setattr(
        engine, "prepare_context", fake_context
    )
    monkeypatch.setattr(
        engine, "search_external_jurisprudence", external
    )

    result = asyncio.run(
        engine.prepare_context_integrated(
            "Documento hipotetico confidencial",
            "ADVERSARIAL", {}, 2
        )
    )

    assert calls == []
    assert result["adversarial_review"][
        "external_search_blocked"
    ] is True

    assert result["jurisprudential_evidence"][
        "external_search_attempted"
    ] is False

    assert result["generation_executed"] is False
    assert result["ratio_decidendi_verified"] is False

    assert result["adversarial_review"][
        "semantic_review_executed"
    ] is False

    assert result["adversarial_review"][
        "automatic_anonymization_executed"
    ] is False

def test_existing_mode_external_search_preserved(monkeypatch):
    calls = []

    def fake_context(query, mode, actor, limit):
        return {
            "mode": mode,
            "knowledge": {"items": []},
            "normative_evidence": {"items": []},
            "jurisprudential_evidence": {"items": []}
        }

    async def external(*args, **kwargs):
        calls.append(args)
        return {
            "candidates": [],
            "external_search_executed": True
        }

    monkeypatch.setattr(
        engine, "prepare_context", fake_context
    )
    monkeypatch.setattr(
        engine, "search_external_jurisprudence", external
    )

    result = asyncio.run(
        engine.prepare_context_integrated(
            "Responsabilidad civil",
            "PROFESIONAL", {}, 2
        )
    )

    assert len(calls) == 1
    assert "adversarial_review" not in result

def test_adversarial_mode_preserved():
    assert engine.normalize_mode(
        "ADVERSARIAL"
    ) == "ADVERSARIAL"
