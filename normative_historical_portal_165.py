"""Authenticated portal package handling; no automatic legal certification."""
from fastapi import HTTPException
import normative_registry_165 as registry
from normative_provenance_165 import validate_historical_provenance
from knowledge_registry_165 import require_manager


def process_package(pdf, evidence, kind, number, title, source_url, visibility, actor, operation=None):
    require_manager(actor)
    historical = "historical_provenance" in evidence
    manifest = evidence.get("historical_provenance")
    if historical and (not isinstance(manifest, dict) or visibility != "ADMIN" or operation not in {"PREVIEW", "IMPORT"}):
        raise HTTPException(422, "Paquete histórico requiere procedencia, acceso ADMIN y operación explícita.")
    if operation == "PREVIEW":
        if not title.strip() or len(title.strip()) > 300 or len(source_url) > 2000 or visibility not in {"ADMIN", "GENERAL"}:
            raise HTTPException(422, "Metadatos inválidos.")
        package = registry.validate_package(pdf, evidence, kind, number)
        if historical:
            validate_historical_provenance(manifest, package, source_url)
        return {"status":"PREVIEW_READY", "sha256":package["sha256"], "page_count":package["page_count"], "instrument_number":package["instrument_number"], "document_stored":False, "review_required":True, "official_source_verified":False, "instrument_identity_verified":False, "vigency_verified":False}
    if historical:
        return registry.store_normative_document(pdf, evidence, kind, number, title, source_url, visibility, actor, historical_provenance=manifest)
    return registry.store_normative_document(pdf, evidence, kind, number, title, source_url, visibility, actor)
