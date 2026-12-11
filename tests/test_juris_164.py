import unittest
import asyncio
import json
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from fastapi import HTTPException
import httpx

from auth_access import require_active_user
from app import (
    app,
    canonical_scj_identifier,
    decision_number_matches,
    extract_dispositive_passage,
    extract_numbered_foundations,
    fetch_document,
    official_request,
    official_stream_request,
    primary_decision_number,
    search_tc,
    search_tc_decisions,
)
from juris_164 import (
    _scj_archive_candidates,
    _scj_candidates,
    _rank_scj_candidates,
    _search_scj_official_archive,
    search_scj_candidates,
)
from foundation_origin_165 import classify_contextual_origin


SCJ_TEXT = """SUPREMA CORTE DE JUSTICIA
PRIMERA SALA DE LA SUPREMA CORTE DE JUSTICIA
SENTENCIA SCJ-TS-24-00123
En fecha 4 de marzo de 2024.
LA SALA, DESPUÉS DE HABER DELIBERADO, CONSIDERA QUE:
1) Esta Suprema Corte establece que la interpretación debe atender el caso concreto.
El Tribunal Constitucional, mediante sentencia TC/0099/22, fue citado como precedente.
FALLA:
ÚNICO: RECHAZA el recurso de casación.
"""


def document(text=SCJ_TEXT, *, extraction_ok=True):
    return {
        "document_type": "PDF",
        "pages": [{"page": 1, "text": text}],
        "full_text": text,
        "page_count": 1,
        "extraction_ok": extraction_ok,
    }


def official_pdf():
    return {
        "final_url": "https://consultasentenciascj.poderjudicial.gob.do/documento.pdf",
        "host": "consultasentenciascj.poderjudicial.gob.do",
        "content_type": "application/pdf",
        "data": b"%PDF-1.7 test bytes",
        "sha256": "a" * 64,
    }


class FoundationExtractionTests(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides[require_active_user] = lambda: {
            "sub": "test-admin",
            "role": "admin",
        }
        self.client = TestClient(app)
        self.payload = {
            "url": "https://consultasentenciascj.poderjudicial.gob.do/documento.pdf",
            "expected_court": "SCJ",
            "expected_number": "SCJ-TS-24-00123",
        }

    def tearDown(self):
        app.dependency_overrides.clear()

    def post_extraction(self, doc=None, extracted=None, extraction_error=None):
        with patch("app.fetch_document", new=AsyncMock(return_value=doc or official_pdf())):
            if extraction_error:
                extractor = patch("app.extract_document_text", side_effect=extraction_error)
            else:
                extractor = patch(
                    "app.extract_document_text",
                    return_value=extracted or document(),
                )
            with extractor:
                return self.client.post("/v1/extract-foundations", json=self.payload)

    def assert_evidence_is_not_a_verified_criterion(self, result):
        self.assertEqual(result["evidence_type"], "EXTRACTED_SOURCE_TEXT")
        self.assertEqual(result["citation_classification"], "NOT_PERFORMED")
        self.assertIsNone(result["interpretation"])
        self.assertEqual(result["criterion_status"], "NOT_VERIFIED")
        self.assertIsNone(result["verified_criterion"])

    def test_verified_pdf_returns_page_anchored_passage_without_certifying_holding(self):
        response = self.post_extraction()
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["source_status"], "VERIFIED_SOURCE")
        self.assertEqual(result["identity_status"], "VERIFIED_IDENTITY")
        self.assertEqual(result["passage_status"], "VERIFIED_PASSAGE")
        self.assertEqual(result["status"], "VERIFIED_PASSAGE")
        self.assert_evidence_is_not_a_verified_criterion(result)
        self.assertEqual(result["legal_holding_status"], "CANDIDATE")
        passage = result["foundations"][0]
        self.assert_evidence_is_not_a_verified_criterion(passage)
        self.assertEqual(passage["decision_number"], "SCJ-TS-24-00123")
        self.assertEqual(passage["tribunal"], "Primera Sala")
        self.assertEqual(passage["date"], "4 de marzo de 2024")
        self.assertEqual(passage["page"], 1)
        self.assertIn("Esta Suprema Corte establece", passage["passage"])
        self.assertFalse(passage["ratio_decidendi_verified"])
        self.assertEqual(result["dispositive_status"], "VERIFIED_PASSAGE")
        self.assertEqual(result["dispositive"]["page"], 1)
        self.assertIn("RECHAZA el recurso", result["dispositive"]["text"])
        self.assertFalse(result["dispositive"]["legal_effect_verified"])

    def test_foundation_limit_supports_document_with_more_than_twenty_sections(self):
        self.payload["limit"] = 27
        response = self.post_extraction()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["extraction_diagnostics"]["limit"], 27)

    def test_analyze_decision_distinguishes_extracted_text_from_criterion(self):
        with patch("app.fetch_document", new=AsyncMock(return_value=official_pdf())), \
             patch("app.extract_document_text", return_value=document()):
            response = self.client.post("/v1/analyze-decision", json={
                **self.payload,
                "legal_issue": "interpretación jurídica y caso concreto",
            })
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assert_evidence_is_not_a_verified_criterion(result)
        self.assertTrue(result["relevant_passages"])
        self.assert_evidence_is_not_a_verified_criterion(result["relevant_passages"][0])
        self.assertIsNone(result["jurisprudential_card"]["ratio_decidendi"])
        self.assertNotIn("_verified_document_bytes", result)
        analyze_parameters = app.openapi()["paths"]["/v1/analyze-decision"]["post"].get(
            "parameters", []
        )
        self.assertNotIn(
            "include_document_bytes",
            {parameter["name"] for parameter in analyze_parameters},
        )

    def test_decision_excerpt_is_source_text_not_interpretation(self):
        with patch("app.fetch_document", new=AsyncMock(return_value=official_pdf())), \
             patch("app.extract_document_text", return_value=document()):
            response = self.client.post("/v1/decision-excerpt", json={
                **self.payload,
                "page": 1,
                "query": "Esta Suprema Corte",
            })
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assert_evidence_is_not_a_verified_criterion(result)
        self.assertTrue(result["query_found"])
        self.assertFalse(result["ratio_decidendi_verified"])

    def test_scj_title_number_before_chamber_verifies_and_allows_excerpt_reading(self):
        text = (
            "SENTENCIA DEL 29 DE ABRIL DE 2022, NÚM. SCJ-PS-22-1231\n"
            + ("Datos de identificación del expediente. " * 14)
            + "\nLa PRIMERA SALA DE LA SUPREMA CORTE DE JUSTICIA\n"
            "LA SALA, DESPUÉS DE HABER DELIBERADO, CONSIDERA QUE:\n"
            "1) Esta Suprema Corte rechaza el recurso de casación."
        )
        self.payload["expected_number"] = "SCJ-PS-22-1231"
        with patch("app.fetch_document", new=AsyncMock(return_value=official_pdf())), \
             patch("app.extract_document_text", return_value=document(text)):
            verified = self.client.post("/v1/verify-official-pdf", json=self.payload)
            excerpt = self.client.post("/v1/decision-excerpt", json={
                **self.payload, "page": 1, "query": "rechaza el recurso",
            })
        self.assertEqual(verified.status_code, 200)
        self.assertEqual(verified.json()["status"], "PDF_TEXT_VERIFIED")
        self.assertTrue(verified.json()["expected_number_match"])
        self.assertEqual(excerpt.status_code, 200)
        self.assertTrue(excerpt.json()["query_found"])
        self.assertIn("rechaza el recurso", excerpt.json()["excerpt"])

    def test_scj_identifier_normalizes_extraction_layout_without_loosening_identity(self):
        text = (
            "SUPREMA CORTE DE JUSTICIA\n"
            "SENTENCIA SCJ –\n PS –\n 22 –\n 1231\n"
            "Citada: SCJ-PS-22-9999."
        )
        self.assertEqual(
            primary_decision_number(text, "SCJ"), "SCJ-PS-22-1231"
        )
        self.assertTrue(
            decision_number_matches(text, "SCJ", "NÚM. SCJ PS 22 1231")
        )
        self.assertEqual(
            canonical_scj_identifier("SCJ – PS – 22 – 1231"),
            "SCJ-PS-22-1231",
        )
        self.assertFalse(
            decision_number_matches(text, "SCJ", "SCJ-PS-22-9999")
        )
        self.assertIsNone(canonical_scj_identifier("SCJ-PS-22-12"))
        self.assertIsNone(canonical_scj_identifier("SCJ-PS-20222-1231"))

    def test_multiple_scj_title_identifiers_remain_unresolved(self):
        text = (
            "SENTENCIA DEL 29 DE ABRIL DE 2022, NÚM. SCJ-PS-22-1231\n"
            "SENTENCIA DEL 30 DE ABRIL DE 2022, NÚM. SCJ-PS-22-1232\n"
            "PRIMERA SALA DE LA SUPREMA CORTE DE JUSTICIA\n"
        )
        self.assertIsNone(primary_decision_number(text, "SCJ"))
        self.assertFalse(
            decision_number_matches(text, "SCJ", "SCJ-PS-22-1231")
        )

    def test_verify_official_pdf_rejects_incomplete_wrong_court_and_wrong_number(self):
        self.payload["expected_number"] = "SCJ-PS-22-1231"
        cases = [
            (document("", extraction_ok=False), "SCJ", "SCJ-PS-22-1231"),
            (
                document(
                    "TRIBUNAL CONSTITUCIONAL\n"
                    "SENTENCIA TC/0042/24\n"
                    "Citada: SCJ-PS-22-1231."
                ),
                "SCJ",
                "SCJ-PS-22-1231",
            ),
            (
                document(
                    "SUPREMA CORTE DE JUSTICIA\n"
                    "SENTENCIA SCJ-PS-22-1231."
                ),
                "SCJ",
                "SCJ-PS-22-1232",
            ),
        ]
        for extracted, expected_court, expected_number in cases:
            with self.subTest(expected_court=expected_court, expected_number=expected_number), \
                 patch("app.fetch_document", new=AsyncMock(return_value=official_pdf())), \
                 patch("app.extract_document_text", return_value=extracted):
                result = self.client.post("/v1/verify-official-pdf", json={
                    **self.payload,
                    "expected_court": expected_court,
                    "expected_number": expected_number,
                }).json()
            self.assertEqual(result["status"], "PDF_REQUIRES_REVIEW")
            self.assertFalse(result["expected_number_match"])

    def test_promote_holding_keeps_criterion_unverified_without_review(self):
        with patch("app.fetch_document", new=AsyncMock(return_value=official_pdf())), \
             patch("app.extract_document_text", return_value=document()):
            response = self.client.post("/v1/promote-holding", json={
                **self.payload,
                "legal_issue": "interpretación jurídica y caso concreto",
                "legal_proposition": "La interpretación depende del análisis concreto del tribunal.",
                "support_quote": "Esta cita inventada no aparece en el documento oficial.",
                "support_page": 1,
                "judicial_reasoning_reviewed": False,
            })
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["status"], "HOLDING_NOT_PROMOTED")
        self.assert_evidence_is_not_a_verified_criterion(result)
        self.assertIsNone(result["legal_proposition"])

    def test_cited_tc_number_does_not_replace_scj_identity(self):
        response = self.post_extraction()
        result = response.json()
        self.assertEqual(result["metadata"]["decision_number"], "SCJ-TS-24-00123")
        self.assertEqual(result["identity_status"], "VERIFIED_IDENTITY")
        self.assertEqual(result["foundations"][0]["decision_number"], "SCJ-TS-24-00123")

    def test_wrong_court_is_not_verified_even_when_other_court_is_cited(self):
        self.payload["expected_court"] = "TC"
        self.payload["expected_number"] = "TC/0099/22"
        response = self.post_extraction()
        result = response.json()
        self.assertEqual(result["source_status"], "VERIFIED_SOURCE")
        self.assertEqual(result["identity_status"], "NOT_VERIFIED")
        self.assertEqual(result["passage_status"], "NOT_VERIFIED")
        self.assertEqual(result["foundations"], [])

    def test_wrong_primary_number_is_not_mistaken_for_cross_reference(self):
        self.payload["expected_number"] = "SCJ-TS-24-00999"
        result = self.post_extraction().json()
        self.assertEqual(result["identity_status"], "NOT_VERIFIED")
        self.assertEqual(result["passage_status"], "NOT_VERIFIED")

    def test_official_html_is_not_a_verified_pdf(self):
        html_doc = {
            **official_pdf(),
            "content_type": "text/html",
            "data": b"<html>not a judgment</html>",
        }
        result = self.post_extraction(doc=html_doc).json()
        self.assertEqual(result["status"], "NOT_VERIFIED")
        self.assertEqual(result["source_status"], "NOT_VERIFIED")
        self.assertEqual(result["identity_status"], "NOT_VERIFIED")

    def test_failed_text_extraction_never_verifies_identity_or_passage(self):
        result = self.post_extraction(extracted=document("", extraction_ok=False)).json()
        self.assertEqual(result["source_status"], "VERIFIED_SOURCE")
        self.assertEqual(result["identity_status"], "NOT_VERIFIED")
        self.assertEqual(result["passage_status"], "NOT_VERIFIED")
        self.assertEqual(result["foundations"], [])

    def test_corrupt_pdf_extraction_error_is_explicit(self):
        response = self.post_extraction(
            extraction_error=HTTPException(422, "PDF inválido o ilegible.")
        )
        self.assertEqual(response.status_code, 422)


class ScjSearchParsingTests(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides[require_active_user] = lambda: {
            "sub": "test-admin",
            "role": "admin",
        }

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_fetch_document_reports_official_source_http_status(self):
        for status_code in (403, 404):
            with self.subTest(status_code=status_code):
                class FakeResponse:
                    headers = {}

                    def __init__(self, response_status):
                        self.status_code = response_status

                    async def __aenter__(self):
                        return self

                    async def __aexit__(self, *args):
                        return None

                    def raise_for_status(self):
                        request = httpx.Request(
                            "GET", "https://poderjudicial.gob.do/documento.pdf"
                        )
                        response = httpx.Response(status_code, request=request)
                        raise httpx.HTTPStatusError(
                            "Source error", request=request, response=response
                        )

                class FakeClient:
                    def __init__(self, **kwargs):
                        pass

                    async def __aenter__(self):
                        return self

                    async def __aexit__(self, *args):
                        return None

                    def stream(self, method, url):
                        return FakeResponse(status_code)

                with patch("app.validate_official_url"), \
                     patch("app.httpx.AsyncClient", FakeClient):
                    with self.assertRaises(HTTPException) as raised:
                        asyncio.run(fetch_document(
                            "https://poderjudicial.gob.do/documento.pdf"
                        ))
                self.assertIn(f"HTTP {status_code}", raised.exception.detail)

    def test_fetch_document_reports_timeout_type(self):
        attempts = 0

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url):
                nonlocal attempts
                attempts += 1
                raise httpx.ReadTimeout("official source timed out")

        with patch("app.validate_official_url"), \
             patch("app.httpx.AsyncClient", FakeClient):
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(fetch_document(
                    "https://poderjudicial.gob.do/documento.pdf"
                ))
        self.assertIn("ReadTimeout", raised.exception.detail)
        self.assertEqual(attempts, 3)

    def test_fetch_document_retries_transient_timeout_and_recovers(self):
        attempts = 0

        class FakeResponse:
            status_code = 200
            headers = {"content-type": "application/pdf", "content-length": "8"}
            encoding = "utf-8"

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def aiter_bytes(self):
                yield b"%PDF-1.7"

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url):
                nonlocal attempts
                attempts += 1
                if attempts == 1:
                    raise httpx.ReadTimeout("transient official timeout")
                return FakeResponse()

        with patch("app.validate_official_url"), \
             patch("app.httpx.AsyncClient", FakeClient), \
             patch("app.asyncio.sleep", new=AsyncMock()):
            result = asyncio.run(fetch_document(
                "https://poderjudicial.gob.do/documento.pdf"
            ))
        self.assertEqual(attempts, 2)
        self.assertEqual(result["data"], b"%PDF-1.7")
        self.assertEqual(result["http_status"], 200)

    def test_official_stream_request_does_not_retry_forbidden_or_missing_documents(self):
        for status_code in (403, 404):
            with self.subTest(status_code=status_code):
                attempts = 0

                class FakeResponse:
                    headers = {}

                    def __init__(self):
                        self.status_code = status_code

                    async def __aenter__(self):
                        return self

                    async def __aexit__(self, *args):
                        return None

                    async def aiter_bytes(self):
                        yield b""

                    def raise_for_status(self):
                        request = httpx.Request(
                            "GET", "https://poderjudicial.gob.do/documento.pdf"
                        )
                        response = httpx.Response(status_code, request=request)
                        raise httpx.HTTPStatusError(
                            "Official source rejected request",
                            request=request,
                            response=response,
                        )

                class FakeClient:
                    def stream(self, method, url):
                        nonlocal attempts
                        attempts += 1
                        return FakeResponse()

                with self.assertRaises(httpx.HTTPStatusError), \
                     patch("app.asyncio.sleep", new=AsyncMock()):
                    asyncio.run(official_stream_request(
                        FakeClient(), "GET",
                        "https://poderjudicial.gob.do/documento.pdf",
                        max_bytes=1024,
                    ))
                self.assertEqual(attempts, 1)

    def test_official_request_retries_timeout_and_transient_status(self):
        attempts = 0

        class FakeClient:
            async def get(self, url):
                nonlocal attempts
                attempts += 1
                if attempts == 1:
                    raise httpx.ReadTimeout("transient official timeout")
                request = httpx.Request("GET", url)
                return httpx.Response(
                    503 if attempts == 2 else 200, request=request
                )

        with patch("app.asyncio.sleep", new=AsyncMock()):
            response = asyncio.run(official_request(
                FakeClient(), "get", "https://www.tribunalconstitucional.gob.do/"
            ))
        self.assertEqual(attempts, 3)
        self.assertEqual(response.status_code, 200)

    def test_resolve_tc_pdf_prefers_identity_matched_document_over_unrelated_files(self):
        html_doc = {
            **official_pdf(),
            "final_url": "https://www.tribunalconstitucional.gob.do/consultas/sentencias/tc001924",
            "host": "www.tribunalconstitucional.gob.do",
            "content_type": "text/html",
            "data": b"<html>metadata</html>",
            "text_response": """
              <a href="https://tribunalsitestorage.blob.core.windows.net/media/tc-0019-24.pdf">Descargar</a>
              <a href="https://tribunalsitestorage.blob.core.windows.net/media/iso-certificado.pdf">Certificado</a>
            """,
        }
        request = {
            "url": html_doc["final_url"],
            "expected_court": "TC",
            "expected_number": "TC/0019/24",
        }
        with patch("app.fetch_document", new=AsyncMock(return_value=html_doc)):
            response = TestClient(app).post("/v1/resolve-official-pdf", json=request)
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["status"], "PDF_CANDIDATES_FOUND")
        self.assertEqual(
            result["candidates"],
            ["https://tribunalsitestorage.blob.core.windows.net/media/tc-0019-24.pdf"],
        )

    def test_resolve_pdf_does_not_return_unrelated_official_documents(self):
        html_doc = {
            **official_pdf(),
            "final_url": "https://www.tribunalconstitucional.gob.do/consultas/sentencias/tc001924",
            "host": "www.tribunalconstitucional.gob.do",
            "content_type": "text/html",
            "data": b"<html>metadata</html>",
            "text_response": """
              <a href="https://tribunalsitestorage.blob.core.windows.net/media/iso-certificate.pdf">Certificado</a>
              <a href="https://tribunalsitestorage.blob.core.windows.net/media/annual-report.pdf">Informe</a>
            """,
        }
        with patch("app.fetch_document", new=AsyncMock(return_value=html_doc)):
            response = TestClient(app).post("/v1/resolve-official-pdf", json={
                "url": html_doc["final_url"],
                "expected_court": "TC",
                "expected_number": "TC/0019/24",
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "PDF_NOT_DISCOVERED")
        self.assertEqual(response.json()["candidates"], [])

    def test_dispositive_extraction_uses_final_explicit_marker_and_page_range(self):
        pages = [
            {"page": 1, "text": "Cita: FALLA: anterior decisión citada."},
            {"page": 2, "text": "DECIDE:\nPRIMERO: ADMITE la acción.\nSEGUNDO: ACOGE la acción."},
            {
                "page": 3,
                "text": (
                    "TRIBUNAL CONSTITUCIONAL\n"
                    "Expediente núm. TC-01-2024\n"
                    "parte recurrente y decisión impugnada\n"
                    "Página 3 de 3\n"
                    "TERCERO: ORDENA la notificación.\n"
                    "Tribunal Constitucional.\n"
                    "La presente decisión es dada y firmada por los jueces."
                ),
            },
        ]
        result = extract_dispositive_passage(pages)
        self.assertEqual(result["page"], 2)
        self.assertEqual(result["end_page"], 3)
        self.assertIn("SEGUNDO: ACOGE", result["text"])
        self.assertIn("TERCERO: ORDENA", result["text"])
        self.assertIn("Tribunal Constitucional", result["text"])
        self.assertNotIn("decisión impugnada", result["text"])
        self.assertNotIn("anterior decisión citada", result["text"])
        self.assertNotIn("dada y firmada", result["text"])

    def test_scj_foundation_markers_without_extraction_space_are_retained(self):
        pages = [{
            "page": 1,
            "text": (
                "LA SALA, DESPUÉS DE HABER DELIBERADO:\n"
                "1) Primer fundamento judicial.\n"
                "2)Segundo fundamento judicial."
            ),
        }]
        units = extract_numbered_foundations(pages, "SCJ")
        self.assertEqual([unit["foundation_number"] for unit in units], ["1", "2"])

    def test_tc_decimal_foundations_are_extracted_as_distinct_page_anchored_units(self):
        pages = [{
            "page": 3,
            "text": (
                "II. Consideraciones y fundamentos\n"
                "9. Admisibilidad del recurso\n"
                "9.1 Previo a referirnos a la admisibilidad.\n"
                "9.2En cuanto al plazo aplicable."
            ),
        }]
        units = extract_numbered_foundations(pages, "TC")
        self.assertEqual(
            [unit["foundation_number"] for unit in units], ["9", "9.1", "9.2"]
        )
        self.assertTrue(all(unit["page"] == unit["end_page"] == 3 for unit in units))

    def test_scj_search_plan_is_explicitly_not_executed_and_does_not_claim_filters_applied(self):
        response = TestClient(app).get(
            "/v1/scj/search-plan",
            params={
                "q": "responsabilidad civil",
                "chamber": "Primera Sala",
                "matter": "Civil y Comercial",
                "year_from": 2020,
                "year_to": 2024,
            },
        )
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["status"], "SEARCH_PLAN_ONLY")
        self.assertFalse(result["search_executed"])
        self.assertFalse(result["filters_applied"])
        self.assertEqual(result["filters"]["sala"], "Primera Sala")
        self.assertEqual(result["filters"]["desde"], 2020)

    def test_scj_archive_html_without_explicit_empty_state_is_extraction_failure(self):
        class FakeResponse:
            status_code = 200
            headers = {"content-type": "text/html; charset=utf-8"}
            text = "<html><body><main>Portal institucional</main></body></html>"
            url = httpx.URL("https://poderjudicial.gob.do/?s=consulta")

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, **kwargs):
                return FakeResponse()

        with patch("juris_164.httpx.AsyncClient", FakeClient):
            result = asyncio.run(_search_scj_official_archive(
                "consulta",
                lambda host: bool(host and host.endswith("poderjudicial.gob.do")),
                lambda url: None,
            ))
        self.assertEqual(result["status"], "EXTRACTION_FAILED")
        self.assertEqual(result["results"], [])
        self.assertEqual(result["search_url"], "https://poderjudicial.gob.do/?s=consulta")

    def test_scj_archive_explicit_empty_state_confirms_only_that_archive_query(self):
        class FakeResponse:
            status_code = 200
            headers = {"content-type": "text/html; charset=utf-8"}
            text = """<html><body class="search search-no-results">
              <div class="elementor-posts-container">
                <div class="elementor-posts-nothing-found">
                  Parece que no podemos encontrar lo que buscas. Intente nuevamente con otros términos.
                </div>
              </div>
            </body></html>"""
            url = httpx.URL("https://poderjudicial.gob.do/?s=consulta")

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, **kwargs):
                return FakeResponse()

        with patch("juris_164.httpx.AsyncClient", FakeClient):
            result = asyncio.run(_search_scj_official_archive(
                "consulta",
                lambda host: bool(host and host.endswith("poderjudicial.gob.do")),
                lambda url: None,
            ))
        self.assertEqual(result["status"], "NO_RESULTS_CONFIRMED")
        self.assertEqual(result["results"], [])
        self.assertTrue(result["search_executed"])

    def test_scj_archive_generic_empty_text_without_official_state_is_extraction_failure(self):
        class FakeResponse:
            status_code = 200
            headers = {"content-type": "text/html; charset=utf-8"}
            text = "<html><body><main>No se encontraron resultados</main></body></html>"
            url = httpx.URL("https://poderjudicial.gob.do/?s=consulta")

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, **kwargs):
                return FakeResponse()

        with patch("juris_164.httpx.AsyncClient", FakeClient):
            result = asyncio.run(_search_scj_official_archive(
                "consulta",
                lambda host: bool(host and host.endswith("poderjudicial.gob.do")),
                lambda url: None,
            ))
        self.assertEqual(result["status"], "EXTRACTION_FAILED")
        self.assertTrue(result["search_executed"])
        self.assertEqual(result["results"], [])

    def test_scj_archive_http_403_is_an_access_failure(self):
        class FakeResponse:
            status_code = 403
            headers = {"content-type": "text/html; charset=utf-8"}
            url = httpx.URL("https://poderjudicial.gob.do/?s=consulta")

            def raise_for_status(self):
                request = httpx.Request("GET", str(self.url))
                response = httpx.Response(403, request=request)
                raise httpx.HTTPStatusError(
                    "Forbidden", request=request, response=response
                )

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, **kwargs):
                return FakeResponse()

        with patch("juris_164.httpx.AsyncClient", FakeClient):
            result = asyncio.run(_search_scj_official_archive(
                "consulta",
                lambda host: bool(host and host.endswith("poderjudicial.gob.do")),
                lambda url: None,
            ))
        self.assertEqual(result["status"], "ACCESS_FAILED")
        self.assertEqual(result["http_status"], 403)
        self.assertFalse(result["search_executed"])
        self.assertEqual(result["results"], [])

    def test_scj_search_http_403_is_an_access_failure_not_an_empty_search(self):
        class FakeResponse:
            status_code = 403
            headers = {"content-type": "text/html"}

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def aiter_bytes(self):
                yield b"Forbidden"

            def raise_for_status(self):
                request = httpx.Request("GET", "https://consultasentenciascj.poderjudicial.gob.do/")
                response = httpx.Response(403, request=request)
                raise httpx.HTTPStatusError("Forbidden", request=request, response=response)

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, **kwargs):
                return FakeResponse()

        with patch("app.validate_official_url"), patch("juris_164.httpx.AsyncClient", FakeClient), \
             patch("juris_164._search_scj_official_archive", new=AsyncMock(return_value={"status": "ACCESS_FAILED", "results": [], "search_executed": False})):
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(search_scj_candidates("consulta"))
        self.assertEqual(raised.exception.detail["status"], "ACCESS_FAILED")
        self.assertEqual(raised.exception.detail["http_status"], 403)
        self.assertFalse(raised.exception.detail["search_executed"])

    def test_scj_search_http_404_is_an_access_failure_not_an_empty_search(self):
        class FakeResponse:
            status_code = 404
            headers = {"content-type": "text/html"}

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def raise_for_status(self):
                request = httpx.Request("GET", "https://consultasentenciascj.poderjudicial.gob.do/")
                response = httpx.Response(404, request=request)
                raise httpx.HTTPStatusError("Not found", request=request, response=response)

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, **kwargs):
                return FakeResponse()

        with patch("app.validate_official_url"), patch("juris_164.httpx.AsyncClient", FakeClient), \
             patch("juris_164._search_scj_official_archive", new=AsyncMock(return_value={"status": "ACCESS_FAILED", "results": [], "search_executed": False})):
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(search_scj_candidates("consulta"))
        self.assertEqual(raised.exception.detail["status"], "ACCESS_FAILED")
        self.assertEqual(raised.exception.detail["http_status"], 404)
        self.assertFalse(raised.exception.detail["search_executed"])

    def test_scj_search_timeout_is_an_access_failure(self):
        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, **kwargs):
                raise httpx.ReadTimeout("portal timed out")

        with patch("app.validate_official_url"), patch("juris_164.httpx.AsyncClient", FakeClient), \
             patch("juris_164._search_scj_official_archive", new=AsyncMock(return_value={"status": "ACCESS_FAILED", "results": [], "search_executed": False})):
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(search_scj_candidates("consulta"))
        self.assertEqual(raised.exception.detail["status"], "ACCESS_FAILED")
        self.assertEqual(raised.exception.detail["error_type"], "ReadTimeout")
        self.assertFalse(raised.exception.detail["search_executed"])

    def test_scj_four_digit_year_identifier_is_recognized_from_official_pdf_text(self):
        text = """REPÚBLICA DOMINICANA
SUPREMA CORTE DE JUSTICIA
SCJ-TS-2024-01248
La Tercera Sala de la Suprema Corte de Justicia, en fecha 31 de julio de 2024,
dicta la siguiente sentencia.
"""
        self.assertEqual(primary_decision_number(text, "SCJ"), "SCJ-TS-2024-01248")
        self.assertTrue(
            decision_number_matches(text, "SCJ", "SCJ-TS-2024-01248")
        )

    def test_scj_archive_extracts_official_judgment_link_as_unverified_candidate(self):
        article = """<html><body>
          <div class="elementor-widget-theme-post-content">
            <p>La Tercera Sala de la Suprema Corte de Justicia, en fecha 31 de
            julio de 2024, emitió la sentencia número SCJ-TS-2024-01248.</p>
            <p>La sentencia íntegra se puede visualizar
            <a href="https://transparencia.poderjudicial.gob.do/documentos/PDF/sentencias_destacadas/2023-RECA-00992.pdf">aquí.</a></p>
          </div>
        </body></html>"""
        results = _scj_archive_candidates(
            article,
            "https://poderjudicial.gob.do/decisiones/ejemplo/",
            "Publicación institucional",
            lambda host: bool(host and host.endswith("poderjudicial.gob.do")),
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["decision_number"], "SCJ-TS-2024-01248")
        self.assertEqual(results[0]["tribunal"], "Tercera Sala de la Suprema Corte de Justicia")
        self.assertEqual(results[0]["date"], "31 de julio de 2024")
        self.assertEqual(results[0]["status"], "CANDIDATE")
        self.assertEqual(results[0]["source_status"], "NOT_VERIFIED")
        self.assertFalse(results[0]["official_document_verified"])
        self.assertFalse(results[0]["ratio_decidendi_verified"])
        self.assertTrue(results[0]["source_url"].endswith("2023-RECA-00992.pdf"))

    def test_scj_archive_rejects_unofficial_or_unrelated_pdf_links(self):
        article = """<div class="elementor-widget-theme-post-content">
          <p>Sentencia SCJ-TS-2024-01248 de la Tercera Sala de la Suprema Corte de Justicia.</p>
          <p>Certificado <a href="https://example.com/sentencia.pdf">aquí</a></p>
        </div>"""
        results = _scj_archive_candidates(
            article,
            "https://poderjudicial.gob.do/decisiones/ejemplo/",
            "Publicación institucional",
            lambda host: bool(host and host.endswith("poderjudicial.gob.do")),
        )
        self.assertEqual(results, [])

    def test_scj_archive_fetches_post_id_without_adding_a_referrer(self):
        requests = []
        listing = """<article class="post-41099">
          <h2><a href="https://poderjudicial.gob.do/sentencia-scj/">Sentencia SCJ</a></h2>
        </article>"""
        article = """<div class="elementor-widget-theme-post-content">
          <p>Sentencia SCJ-TS-2024-01248 de la Tercera Sala de la Suprema Corte de Justicia.</p>
          <p>Sentencia íntegra <a href="https://transparencia.poderjudicial.gob.do/documentos/sentencia.pdf">aquí</a></p>
        </div>"""

        class FakeResponse:
            status_code = 200
            headers = {"content-type": "text/html; charset=utf-8"}

            def __init__(self, text, url):
                self.text = text
                self.url = httpx.URL(url)

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, **kwargs):
                requests.append((url, kwargs))
                if "params" in kwargs:
                    return FakeResponse(
                        listing,
                        "https://poderjudicial.gob.do/?s=SCJ-TS-2024-01248",
                    )
                return FakeResponse(article, "https://poderjudicial.gob.do/?p=41099")

        with patch("juris_164.httpx.AsyncClient", FakeClient):
            result = asyncio.run(_search_scj_official_archive(
                "SCJ-TS-2024-01248",
                lambda host: bool(host and host.endswith("poderjudicial.gob.do")),
                lambda url: None,
            ))

        self.assertEqual(result["status"], "CANDIDATES_FOUND")
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(
            str(requests[1][0]),
            "https://poderjudicial.gob.do/?p=41099",
        )
        self.assertEqual(requests[1][1], {})

    def test_tc_search_extracts_an_official_decision_as_unverified_candidate(self):
        class FakeResponse:
            status_code = 200
            headers = {"content-type": "text/html; charset=utf-8"}
            url = httpx.URL("https://www.tribunalconstitucional.gob.do/consultas/sentencias/")
            text = (
                '<input id="searchString" value="TC/1100/26">'
                '<script>var filter = "2026";</script>'
                '<article><span>Tribunal Constitucional 2026-03-01</span>'
                '<a href="/consultas/secretaría/sentencias/tc110026">'
                "TC/1100/26</a>"
                "</article>"
            )

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, params):
                requests.append((url, params))
                return FakeResponse()

        requests = []
        with patch("app.httpx.AsyncClient", FakeClient):
            result = asyncio.run(search_tc_decisions("  TC/1100/26  ", 2026, 5))
        self.assertEqual(result["status"], "CANDIDATES_FOUND")
        self.assertTrue(result["search_executed"])
        self.assertEqual(result["query"], "TC/1100/26")
        self.assertEqual(requests[0][1]["searchString"], "TC/1100/26")
        self.assertEqual(result["results"][0]["decision_number"], "TC/1100/26")
        self.assertEqual(result["results"][0]["tribunal"], "Tribunal Constitucional")
        self.assertEqual(result["results"][0]["date"], "2026-03-01")
        self.assertEqual(result["results"][0]["verification_status"], "CANDIDATE")
        self.assertEqual(result["results"][0]["source_status"], "NOT_VERIFIED")
        self.assertFalse(result["results"][0]["official_document_verified"])
        self.assertFalse(result["results"][0]["ratio_decidendi_verified"])

    def test_tc_search_uses_standard_http_profile_and_clears_default_year_filter(self):
        class FakeResponse:
            status_code = 200
            headers = {"content-type": "text/html; charset=utf-8"}
            url = httpx.URL(
                "https://www.tribunalconstitucional.gob.do/consultas/sentencias/"
            )
            text = (
                '<input id="searchString" value="TC/0019/24">'
                '<article><span>Tribunal Constitucional 2024-05-08</span>'
                '<a href="/consultas/secretaría/sentencias/tc001924">'
                "TC/0019/24</a></article>"
            )

            def raise_for_status(self):
                return None

        client_options = {}
        request_params = {}

        class FakeClient:
            def __init__(self, **kwargs):
                client_options.update(kwargs)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, params):
                request_params.update(params)
                return FakeResponse()

        with patch("app.httpx.AsyncClient", FakeClient):
            result = asyncio.run(search_tc_decisions("TC/0019/24", None, 3))

        self.assertEqual(result["status"], "CANDIDATES_FOUND")
        self.assertEqual(result["results"][0]["decision_number"], "TC/0019/24")
        self.assertEqual(result["results"][0]["source_status"], "NOT_VERIFIED")
        self.assertFalse(result["results"][0]["official_document_verified"])
        self.assertIsInstance(client_options["timeout"], httpx.Timeout)
        self.assertEqual(client_options["timeout"].read, 90.0)
        self.assertEqual(client_options["timeout"].connect, 10.0)
        self.assertTrue(client_options["follow_redirects"])
        self.assertFalse(client_options["trust_env"])
        self.assertEqual(request_params["filtery"], "")
        self.assertEqual(request_params["criteriay"], "")

    def test_tc_search_falls_back_after_official_406(self):
        class FakeResponse:
            headers = {"content-type": "text/html; charset=utf-8"}
            url = httpx.URL(
                "https://www.tribunalconstitucional.gob.do/consultas/secretaria/sentencias/"
            )
            text = (
                '<input id="searchString" value="TC/0019/24">'
                '<article><a href="/consultas/secretaría/sentencias/tc001924">'
                'TC/0019/24</a></article>'
            )

            def __init__(self, status_code):
                self.status_code = status_code

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise httpx.HTTPStatusError(
                        "HTTP error",
                        request=httpx.Request("GET", str(self.url)),
                        response=httpx.Response(self.status_code, request=httpx.Request("GET", str(self.url))),
                    )

        attempted = []

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, params):
                attempted.append(url)
                if len(attempted) == 1:
                    return FakeResponse(406)
                return FakeResponse(200)

        with patch("app.httpx.AsyncClient", FakeClient):
            result = asyncio.run(search_tc_decisions("TC/0019/24", None, 3))

        self.assertEqual(result["status"], "CANDIDATES_FOUND")
        self.assertEqual(result["results"][0]["decision_number"], "TC/0019/24")
        self.assertEqual(len(attempted), 2)
        self.assertIn("secretaria", attempted[1])

    def test_tc_exact_number_uses_official_decision_page_after_all_search_routes_reject(self):
        class FakeResponse:
            status_code = 406

            def __init__(self, url):
                self.url = httpx.URL(url)

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, params):
                return FakeResponse(url)

        page_url = (
            "https://www.tribunalconstitucional.gob.do/consultas/"
            "secretar%C3%ADa/sentencias/tc001924"
        )
        pdf_url = (
            "https://tribunalsitestorage.blob.core.windows.net/media/53968/"
            "tc-0019-24-tc-04-2023-0274.pdf"
        )
        page_html = (
            "<html><h1>Detalle sentencia TC/0019/24</h1>"
            f'<a href="{pdf_url}">Descargar</a></html>'
        )
        direct_document = {
            "final_url": page_url,
            "content_type": "text/html",
            "data": page_html.encode(),
            "text_response": page_html,
        }

        with patch("app.httpx.AsyncClient", FakeClient), patch(
            "app.fetch_document", new=AsyncMock(return_value=direct_document)
        ) as fetch:
            result = asyncio.run(search_tc_decisions("TC/0019/24", None, 3))

        self.assertEqual(result["status"], "CANDIDATES_FOUND")
        self.assertEqual(len(result["attempted_official_statuses"]), 3)
        self.assertTrue(all(
            attempt["http_status"] == 406
            for attempt in result["attempted_official_statuses"]
        ))
        self.assertEqual(result["results"][0]["decision_number"], "TC/0019/24")
        self.assertEqual(result["results"][0]["source_url"], pdf_url)
        self.assertEqual(result["results"][0]["official_page_url"], page_url)
        self.assertFalse(result["results"][0]["official_document_verified"])
        self.assertFalse(result["results"][0]["ratio_decidendi_verified"])
        fetch.assert_awaited_once_with(page_url)

    def test_tc_topic_search_failure_does_not_claim_no_results_or_guess_a_number(self):
        class FakeResponse:
            status_code = 406

            def __init__(self, url):
                self.url = httpx.URL(url)

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, params):
                return FakeResponse(url)

        with patch("app.httpx.AsyncClient", FakeClient), patch(
            "app.fetch_document", new=AsyncMock()
        ) as fetch:
            result = asyncio.run(search_tc_decisions("debido proceso", None, 3))

        self.assertEqual(result["status"], "ACCESS_FAILED")
        self.assertEqual(result["results"], [])
        self.assertIsNone(result["direct_number_lookup"])
        self.assertIn("rechazaron", result["message"])
        fetch.assert_not_awaited()

    def test_scj_ranking_marks_filters_and_relevance_unverified(self):
        candidates = [
            {"decision_number": "SCJ-PS-22-1231", "tribunal": "PRIMERA SALA",
             "date": "2022-04-29T00:00:00"},
            {"decision_number": "SCJ-SS-22-9999", "tribunal": "SEGUNDA SALA",
             "date": "2024-03-04T00:00:00"},
        ]
        ranked = _rank_scj_candidates(
            candidates,
            "responsabilidad civil",
            "Primera Sala",
            "Civil",
            2020,
            2026,
        )
        self.assertEqual(ranked[0]["decision_number"], "SCJ-PS-22-1231")
        self.assertEqual(ranked[0]["metadata_relevance"]["chamber_match"], True)
        self.assertEqual(ranked[0]["metadata_relevance"]["matter_match"], None)
        self.assertEqual(ranked[0]["metadata_relevance"]["year_match"], True)
        for candidate in ranked:
            self.assertEqual(candidate["relevance_status"], "NOT_VERIFIED")
            self.assertFalse(candidate["legal_relevance_verified"])
            self.assertTrue(candidate["relevance_review_required"])

    def test_tc_legacy_adapter_preserves_integrated_search_status(self):
        class FakeResponse:
            status_code = 200
            headers = {"content-type": "text/html"}
            url = httpx.URL("https://www.tribunalconstitucional.gob.do/consultas/sentencias/")
            text = (
                '<input id="searchString" value="TC/1100/26">'
                '<script>var filter = "2026";</script>'
                '<a href="/consultas/secretaría/sentencias/tc110026">TC/1100/26</a>'
            )

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, params):
                return FakeResponse()

        with patch("app.httpx.AsyncClient", FakeClient):
            result = asyncio.run(search_tc("TC/1100/26", 2026, 5))
        self.assertEqual(result["status"], "LOCATED_RESULTS")
        self.assertTrue(result["search_executed"])

    def test_tc_explicit_empty_state_confirms_only_this_query_has_no_results(self):
        class FakeResponse:
            status_code = 200
            headers = {"content-type": "text/html"}
            url = httpx.URL("https://www.tribunalconstitucional.gob.do/consultas/sentencias/")
            text = (
                '<input id="searchString" value="referencia jurídica">'
                "<h4>No hay resultados para mostrar</h4>"
            )

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, params):
                requests.append(params)
                return FakeResponse()

        requests = []
        with patch("app.httpx.AsyncClient", FakeClient):
            result = asyncio.run(search_tc(" referencia   jurídica ", None, 5))
        self.assertEqual(result["status"], "NO_RESULTS_CONFIRMED")
        self.assertTrue(result["search_executed"])
        self.assertEqual(result["query"], "referencia jurídica")
        self.assertEqual(result["results"], [])
        self.assertEqual(requests[0]["filtery"], "")
        self.assertEqual(requests[0]["criteriay"], "")

    def test_tc_empty_page_without_official_empty_state_is_extraction_failure(self):
        class FakeResponse:
            status_code = 200
            headers = {"content-type": "text/html"}
            url = httpx.URL("https://www.tribunalconstitucional.gob.do/consultas/sentencias/")
            text = '<input id="searchString" value="consulta">'

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, params):
                return FakeResponse()

        with patch("app.httpx.AsyncClient", FakeClient):
            result = asyncio.run(search_tc("consulta", None, 5))
        self.assertEqual(result["status"], "EXTRACTION_FAILED")
        self.assertTrue(result["search_executed"])
        self.assertEqual(result["results"], [])

    def test_tc_empty_state_with_unextracted_decision_reference_is_not_confirmed(self):
        class FakeResponse:
            status_code = 200
            headers = {"content-type": "text/html"}
            url = httpx.URL("https://www.tribunalconstitucional.gob.do/consultas/sentencias/")
            text = (
                '<input id="searchString" value="consulta">'
                "<h4>No hay resultados para mostrar</h4>"
                "<p>TC/1234/24</p>"
            )

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, params):
                return FakeResponse()

        with patch("app.httpx.AsyncClient", FakeClient):
            result = asyncio.run(search_tc("consulta", None, 5))
        self.assertEqual(result["status"], "EXTRACTION_FAILED")
        self.assertTrue(result["search_executed"])
        self.assertEqual(result["results"], [])

    def test_tc_connection_failure_is_distinguished_from_extraction_failure(self):
        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, params):
                raise httpx.ConnectError("connection refused")

        with patch("app.httpx.AsyncClient", FakeClient):
            result = asyncio.run(search_tc("consulta", None, 5))
        self.assertEqual(result["status"], "ACCESS_FAILED")
        self.assertFalse(result["search_executed"])
        self.assertEqual(result["results"], [])

    def test_tc_http_403_is_an_access_failure(self):
        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, params):
                request = httpx.Request("GET", str(url))
                response = httpx.Response(403, request=request)
                raise httpx.HTTPStatusError("Forbidden", request=request, response=response)

        with patch("app.httpx.AsyncClient", FakeClient):
            result = asyncio.run(search_tc("consulta", None, 5))
        self.assertEqual(result["status"], "ACCESS_FAILED")
        self.assertEqual(result["http_status"], 403)
        self.assertFalse(result["search_executed"])

    def test_tc_http_404_is_an_access_failure(self):
        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, params):
                request = httpx.Request("GET", str(url))
                response = httpx.Response(404, request=request)
                raise httpx.HTTPStatusError("Not found", request=request, response=response)

        with patch("app.httpx.AsyncClient", FakeClient):
            result = asyncio.run(search_tc_decisions("consulta", None, 5))
        self.assertEqual(result["status"], "ACCESS_FAILED")
        self.assertEqual(result["http_status"], 404)
        self.assertFalse(result["search_executed"])

    def test_tc_timeout_is_an_access_failure(self):
        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, params):
                raise httpx.ReadTimeout("portal timed out")

        with patch("app.httpx.AsyncClient", FakeClient):
            result = asyncio.run(search_tc_decisions("consulta", None, 5))
        self.assertEqual(result["status"], "ACCESS_FAILED")
        self.assertEqual(result["error_type"], "ReadTimeout")
        self.assertFalse(result["search_executed"])

    def test_tc_year_filter_must_be_echoed_by_the_official_page(self):
        class FakeResponse:
            status_code = 200
            headers = {"content-type": "text/html"}
            url = httpx.URL("https://www.tribunalconstitucional.gob.do/consultas/sentencias/")
            text = (
                '<input id="searchString" value="consulta">'
                '<script>var filter = "2023";</script>'
            )

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, params):
                self.params = params
                return FakeResponse()

        with patch("app.httpx.AsyncClient", FakeClient):
            result = asyncio.run(search_tc("consulta", 2024, 5))
        self.assertEqual(result["status"], "EXTRACTION_FAILED")
        self.assertFalse(result["search_executed"])
        self.assertEqual(result["results"], [])

    def test_tc_query_echo_mismatch_is_not_a_confirmed_empty_search(self):
        class FakeResponse:
            status_code = 200
            headers = {"content-type": "text/html"}
            url = httpx.URL("https://www.tribunalconstitucional.gob.do/consultas/sentencias/")
            text = (
                '<input id="searchString" value="otra consulta">'
                "<h4>No hay resultados para mostrar</h4>"
            )

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url, params):
                return FakeResponse()

        with patch("app.httpx.AsyncClient", FakeClient):
            result = asyncio.run(search_tc("consulta", None, 5))
        self.assertEqual(result["status"], "EXTRACTION_FAILED")
        self.assertFalse(result["search_executed"])

    def test_official_search_rows_are_candidates_not_verified_decisions(self):
        payload = {
            "recordsFiltered": 1,
            "data": [{
                "noSentencia": "NÚM. SCJ-PS-22-1231",
                "noUnico": "2024-R00001",
                "descTribunal": "PRIMERA SALA",
                "fechaFallo": "2024-03-04",
                "urlBlob": "https://consultasentenciascj.poderjudicial.gob.do/files/decision.pdf",
            }],
        }
        results, count = _scj_candidates(
            payload, lambda host: host == "consultasentenciascj.poderjudicial.gob.do"
        )
        self.assertEqual(count, 1)
        self.assertEqual(results[0]["status"], "CANDIDATE")
        self.assertEqual(results[0]["source_status"], "NOT_VERIFIED")
        self.assertEqual(results[0]["identity_status"], "NOT_VERIFIED")
        self.assertEqual(results[0]["passage_status"], "NOT_VERIFIED")
        self.assertEqual(results[0]["decision_number"], "SCJ-PS-22-1231")
        self.assertEqual(
            results[0]["reported_decision_number"], "NÚM. SCJ-PS-22-1231"
        )
        self.assertFalse(results[0]["ratio_decidendi_verified"])

    def test_unofficial_document_link_is_not_returned_as_official_source(self):
        payload = {
            "recordsFiltered": 1,
            "data": [{"urlBlob": "https://example.com/fake.pdf"}],
        }
        results, _ = _scj_candidates(payload, lambda host: False)
        self.assertEqual(results, [])

    def test_unrecognized_search_response_is_not_reported_as_empty_results(self):
        self.assertIsNone(_scj_candidates({"error": "temporarily unavailable"}, lambda _: True))

    def test_scj_search_posts_to_official_data_endpoint_and_returns_candidates(self):
        portal = b"""<html><select id="cbSala">
          <option value="1">PRIMERA SALA SUPREMA CORTE DE JUSTICIA</option>
        </select><select id="cbMateria">
          <option value="2">CIVIL Y COMERCIAL</option>
        </select><select id="cbAno">
          <option value="2024">2024</option>
        </select></html>"""
        response_body = (
            b'{"recordsFiltered":1,"data":[{"noSentencia":"SCJ-TS-24-00123",'
            b'"urlBlob":"https://consultasentenciascj.poderjudicial.gob.do/decision.pdf"}]}'
        )
        posted = []

        class FakeResponse:
            status_code = 200

            def __init__(self, content, content_type):
                self.content = content
                self.headers = {"content-type": content_type}

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def aiter_bytes(self):
                yield self.content

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, **kwargs):
                if method == "GET":
                    return FakeResponse(portal, "text/html")
                posted.append((url, kwargs["data"]))
                return FakeResponse(response_body, "application/json")

        with patch("app.validate_official_url"), patch("juris_164.httpx.AsyncClient", FakeClient):
            result = asyncio.run(search_scj_candidates(
                "  responsabilidad \n civil  ", "Primera Sala", "Civil y Comercial",
                2024, 2024, 3,
            ))
        self.assertEqual(result["status"], "CANDIDATES_FOUND")
        self.assertTrue(result["search_executed"])
        self.assertEqual(result["query"], "responsabilidad civil")
        self.assertEqual(result["results"][0]["decision_number"], "SCJ-TS-24-00123")
        self.assertEqual(len(posted), 1)
        self.assertEqual(posted[0][1]["IdTribunal"], "1")
        self.assertEqual(posted[0][1]["Materia"], "2")
        self.assertEqual(posted[0][1]["Ano"], "2024")
        self.assertEqual(posted[0][1]["Contenido"], "responsabilidad civil")

    def test_scj_search_without_year_uses_the_portals_unfiltered_year_value(self):
        portal = b"""<html><select id="cbSala"></select><select id="cbMateria"></select>
          <select id="cbAno"><option value="2024">2024</option></select></html>"""
        response_body = (
            b'{"recordsFiltered":1,"recordsTotal":1,"data":[{"noSentencia":"SCJ-TS-24-00123",'
            b'"urlBlob":"https://consultasentenciascj.poderjudicial.gob.do/decision.pdf"}]}'
        )
        posted = []

        class FakeResponse:
            status_code = 200

            def __init__(self, content, content_type):
                self.content = content
                self.headers = {"content-type": content_type}

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def aiter_bytes(self):
                yield self.content

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, **kwargs):
                if method == "GET":
                    return FakeResponse(portal, "text/html")
                posted.append(kwargs["data"])
                return FakeResponse(response_body, "application/json")

        with patch("app.validate_official_url"), \
             patch("juris_164.httpx.AsyncClient", FakeClient), \
             patch("juris_164._search_scj_official_archive",
                   new=AsyncMock()) as search_archive:
            result = asyncio.run(search_scj_candidates("Constitución", limit=1))

        self.assertEqual(result["status"], "CANDIDATES_FOUND")
        self.assertTrue(result["search_executed"])
        self.assertEqual(result["official_results_reported"], 1)
        self.assertEqual(posted[0]["Ano"], "")
        self.assertEqual(posted[0]["IdTipoDocumento"], "1")
        self.assertEqual(result["results"][0]["decision_number"], "SCJ-TS-24-00123")
        self.assertEqual(result["results"][0]["source_status"], "NOT_VERIFIED")
        self.assertFalse(result["results"][0]["official_document_verified"])
        self.assertFalse(result["results"][0]["ratio_decidendi_verified"])
        search_archive.assert_not_awaited()

    def test_scj_primary_zero_preserves_alternative_source_status(self):
        portal = b"""<html><select id="cbSala"><option value="1">PRIMERA SALA</option></select>
          <select id="cbMateria"><option value="2">CIVIL Y COMERCIAL</option></select>
          <select id="cbAno"><option value="2024">2024</option></select></html>"""
        response_body = b'{"recordsFiltered":0,"recordsTotal":0,"data":[]}'

        class FakeResponse:
            status_code = 200

            def __init__(self, content, content_type):
                self.content = content
                self.headers = {"content-type": content_type}

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def aiter_bytes(self):
                yield self.content

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, **kwargs):
                if method == "GET":
                    return FakeResponse(portal, "text/html")
                return FakeResponse(response_body, "application/json")

        expected_statuses = {
            "ACCESS_FAILED": "ACCESS_FAILED",
            "EXTRACTION_FAILED": "EXTRACTION_FAILED",
            "NO_RESULTS_CONFIRMED": "NO_RESULTS_CONFIRMED",
        }
        for archive_status, expected_status in expected_statuses.items():
            no_archive = {
                "status": archive_status,
                "search_url": "https://poderjudicial.gob.do/",
                "results": [],
                "search_executed": archive_status != "ACCESS_FAILED",
                "message": f"Archive reported {archive_status}",
            }
            with self.subTest(archive_status=archive_status), \
                 patch("app.validate_official_url"), \
                 patch("juris_164.httpx.AsyncClient", FakeClient), \
                 patch("juris_164._search_scj_official_archive",
                       new=AsyncMock(return_value=no_archive)):
                result = asyncio.run(search_scj_candidates(
                    "  sin   coincidencias ", limit=3
                ))
            self.assertEqual(result["status"], expected_status)
            self.assertTrue(result["search_executed"])
            self.assertEqual(result["query"], "sin coincidencias")
            self.assertEqual(result["official_results_reported"], 0)
            self.assertEqual(result["results"], [])
            self.assertEqual(result["archive_search"]["status"], archive_status)
            self.assertEqual(
                result["archive_search"]["search_executed"],
                archive_status != "ACCESS_FAILED",
            )

    def test_scj_falls_back_to_first_party_search_after_primary_zero_results(self):
        portal = b"""<html><select id="cbSala"></select><select id="cbMateria"></select>
          <select id="cbAno"></select></html>"""
        response_body = b'{"recordsFiltered":0,"recordsTotal":0,"data":[]}'

        class FakeResponse:
            status_code = 200

            def __init__(self, content, content_type):
                self.content = content
                self.headers = {"content-type": content_type}

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def aiter_bytes(self):
                yield self.content

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, **kwargs):
                if method == "GET":
                    return FakeResponse(portal, "text/html")
                return FakeResponse(response_body, "application/json")

        candidate = {
            "status": "CANDIDATE",
            "court": "SCJ",
            "decision_number": "SCJ-TS-2024-01248",
            "source_url": "https://transparencia.poderjudicial.gob.do/judgment.pdf",
            "source_status": "NOT_VERIFIED",
            "official_document_verified": False,
            "ratio_decidendi_verified": False,
        }
        archive = {
            "status": "CANDIDATES_FOUND",
            "search_url": "https://poderjudicial.gob.do/",
            "results": [candidate],
            "message": "El buscador institucional localizó un PDF candidato.",
        }
        with patch("app.validate_official_url"), \
             patch("juris_164.httpx.AsyncClient", FakeClient), \
             patch("juris_164._search_scj_official_archive", new=AsyncMock(return_value=archive)):
            result = asyncio.run(search_scj_candidates("SCJ-TS-2024-01248", limit=3))
        self.assertEqual(result["status"], "CANDIDATES_FOUND")
        self.assertEqual(result["official_results_reported"], 0)
        self.assertEqual(result["archive_search"]["status"], "CANDIDATES_FOUND")
        self.assertEqual(result["results"][0]["decision_number"], "SCJ-TS-2024-01248")
        self.assertFalse(result["results"][0]["official_document_verified"])

    def test_scj_archive_separates_low_relevance_candidates(self):
        portal = b"""<html><select id="cbSala"></select><select id="cbMateria"></select>
          <select id="cbAno"></select></html>"""
        response_body = b'{"recordsFiltered":0,"recordsTotal":0,"data":[]}'

        class FakeResponse:
            status_code = 200

            def __init__(self, content, content_type):
                self.content = content
                self.headers = {"content-type": content_type}

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def aiter_bytes(self):
                yield self.content

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, **kwargs):
                if method == "GET":
                    return FakeResponse(portal, "text/html")
                return FakeResponse(response_body, "application/json")

        candidate = {
            "status": "CANDIDATE",
            "court": "SCJ",
            "decision_number": "SCJ-TS-2024-01248",
            "source_url": "https://transparencia.poderjudicial.gob.do/judgment.pdf",
            "source_status": "NOT_VERIFIED",
            "official_document_verified": False,
            "ratio_decidendi_verified": False,
        }
        archive = {
            "status": "CANDIDATES_FOUND",
            "search_url": "https://poderjudicial.gob.do/",
            "results": [candidate],
            "message": "El buscador institucional localizó un PDF candidato.",
        }
        with patch("app.validate_official_url"), \
             patch("juris_164.httpx.AsyncClient", FakeClient), \
             patch("juris_164._search_scj_official_archive", new=AsyncMock(return_value=archive)):
            result = asyncio.run(search_scj_candidates("responsabilidad civil por el hecho de las cosas", limit=3))

        self.assertEqual(result["status"], "NO_RELEVANT_CANDIDATES")
        self.assertEqual(result["results"], [])
        self.assertEqual(len(result["low_relevance_candidates"]), 1)
        self.assertFalse(
            result["low_relevance_candidates"][0]["official_document_verified"]
        )


    def test_scj_candidate_without_document_url_uses_exact_archive_link(self):
        portal = b"""<html><select id="cbSala">
          <option value="1">Primera Sala</option>
        </select><select id="cbMateria">
          <option value="2">Civil y Comercial</option>
        </select><select id="cbAno">
          <option value="2025">2025</option>
        </select></html>"""
        primary_payload = {
            "recordsFiltered": 1,
            "data": [{
                "noSentencia": "SCJ-PS-25-1389",
                "descTribunal": "Primera Sala de la Suprema Corte de Justicia",
                "fechaFallo": "2025-06-10",
                "urlBlob": "",
            }],
        }
        official_pdf = (
            "https://transparencia.poderjudicial.gob.do/"
            "documentos/SCJ-PS-25-1389.pdf"
        )
        archive_candidate = {
            "status": "CANDIDATE",
            "court": "SCJ",
            "decision_number": "SCJ-PS-25-1389",
            "tribunal": "Primera Sala de la Suprema Corte de Justicia",
            "date": "10 de junio de 2025",
            "source_url": official_pdf,
            "official_document_verified": False,
            "ratio_decidendi_verified": False,
        }
        responses = [
            (
                type("Response", (), {
                    "status_code": 200,
                    "headers": {"content-type": "text/html"},
                })(),
                portal,
            ),
            (
                type("Response", (), {
                    "status_code": 200,
                    "headers": {"content-type": "application/json"},
                })(),
                json.dumps(primary_payload).encode(),
            ),
        ]
        posted_forms = []

        async def official_request(client, method, url, **kwargs):
            if method == "POST":
                posted_forms.append(kwargs["data"])
            return responses.pop(0)

        archive_search = AsyncMock(return_value={
            "status": "CANDIDATES_FOUND",
            "search_url": "https://poderjudicial.gob.do/",
            "search_executed": True,
            "results": [
                archive_candidate,
                dict(archive_candidate),
                {
                    **archive_candidate,
                    "decision_number": "SCJ-PS-25-1390",
                    "source_url": "https://transparencia.poderjudicial.gob.do/other.pdf",
                },
            ],
        })

        with patch("app.validate_official_url"), patch(
            "app.official_stream_request", new=official_request
        ), patch(
            "juris_164._search_scj_official_archive",
            new=archive_search,
        ):
            result = asyncio.run(search_scj_candidates(
                "SCJ-PS-25-1389",
                chamber="Primera Sala",
                matter="Civil y Comercial",
                year_from=2025,
                year_to=2025,
                limit=5,
            ))

        self.assertEqual(result["status"], "CANDIDATES_FOUND")
        self.assertTrue(result["search_executed"])
        self.assertEqual(result["filters"]["chamber"], "Primera Sala")
        self.assertEqual(result["filters"]["matter"], "Civil y Comercial")
        self.assertEqual(result["filters"]["year_from"], 2025)
        self.assertEqual(result["filters"]["year_to"], 2025)
        self.assertEqual(posted_forms[0]["IdTribunal"], "1")
        self.assertEqual(posted_forms[0]["Materia"], "2")
        self.assertEqual(posted_forms[0]["Ano"], "2025")
        archive_search.assert_awaited_once()
        self.assertEqual(result["archive_link_resolution"]["status"], "LINKED")
        self.assertEqual(len(result["results"]), 1)
        candidate = result["results"][0]
        self.assertEqual(candidate["decision_number"], "SCJ-PS-25-1389")
        self.assertEqual(candidate["source_url"], official_pdf)
        self.assertEqual(
            candidate["document_link_source"], "OFFICIAL_JUDICIARY_ARCHIVE"
        )
        self.assertEqual(candidate["document_link_status"], "CANDIDATE")
        self.assertFalse(candidate["official_document_verified"])
        self.assertFalse(candidate["ratio_decidendi_verified"])

    def test_scj_reported_rows_without_extractable_candidates_are_not_zero_results(self):
        portal = b"""<html><select id="cbSala"></select><select id="cbMateria"></select>
          <select id="cbAno"></select></html>"""
        response_body = b'{"recordsFiltered":2,"recordsTotal":2,"data":[null,null]}'

        class FakeResponse:
            status_code = 200
            headers = {"content-type": "text/html"}

            def __init__(self, content, content_type):
                self.content = content
                self.headers = {"content-type": content_type}

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def aiter_bytes(self):
                yield self.content

            def raise_for_status(self):
                return None

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, **kwargs):
                if method == "GET":
                    return FakeResponse(portal, "text/html")
                return FakeResponse(response_body, "application/json")

        with patch("app.validate_official_url"), patch("juris_164.httpx.AsyncClient", FakeClient), \
             patch("juris_164._search_scj_official_archive", new=AsyncMock(return_value={"status": "ACCESS_FAILED", "results": [], "search_executed": False})):
            result = asyncio.run(search_scj_candidates("consulta", limit=3))
        self.assertEqual(result["status"], "EXTRACTION_FAILED")
        self.assertTrue(result["search_executed"])
        self.assertEqual(result["official_results_reported"], 2)
        self.assertEqual(result["results"], [])

    def test_scj_connection_failure_has_explicit_access_status(self):
        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            def stream(self, method, url, **kwargs):
                raise httpx.ConnectError("connection refused")

        with patch("app.validate_official_url"), patch("juris_164.httpx.AsyncClient", FakeClient), \
             patch("juris_164._search_scj_official_archive", new=AsyncMock(return_value={"status": "ACCESS_FAILED", "results": [], "search_executed": False})):
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(search_scj_candidates("consulta"))
        self.assertEqual(raised.exception.status_code, 502)
        self.assertEqual(raised.exception.detail["status"], "ACCESS_FAILED")
        self.assertFalse(raised.exception.detail["search_executed"])


def test_cited_precedents_are_identified_without_certifying_judicial_origin():
    unit = {
        "text": "1) Esta Primera Sala cita como precedente la sentencia TC/0099/22.",
        "attribution": "UNDETERMINED_REQUIRES_CONTEXT",
        "attribution_indicators": [],
    }

    result = classify_contextual_origin(unit)

    assert result["reasoning_origin"] == "CITED_PRECEDENT_OR_MIXED_REVIEW"
    assert "explicit_precedent_reference" in result[
        "origin_classification_indicators"
    ]
    assert result["origin_verified"] is False
    assert result["origin_review_required"] is True


if __name__ == "__main__":
    unittest.main()
