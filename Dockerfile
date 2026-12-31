FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-spa poppler-utils && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY prueba_registro_165.py prueba_persistencia_165.py arranque_persistencia_165.py app.py auth_access.py oauth_actions_165.py registry.py registry_promotion.py juris_163.py juris_164.py scj_query_strategy_165.py tc_indexed_recovery.py foundation_origin_165.py document_continuity_165.py web_client_165.py portal_validation_165.py portal_research_165.py mcp_server.py decision_number.py public_pages_165.py knowledge_registry_165.py portal_knowledge_165.py knowledge_import_165.py legal_engine_165.py legal_mode_protocols_165.py ABOUT.md PRIVACY.md TERMS.md SUPPORT.md ./
COPY reasoning_scope_165.py ./
COPY normative_engine_165.py ./
COPY normative_registry_165.py normative_assessment_165.py ./
COPY portal_normative_165.py ./
COPY legal_audit_165.py legal_generation_165.py ./
COPY adversarial_engine_165.py ./
COPY normative_import_mcp_165.py ./
COPY normative_ocr_165.py ./
COPY normative_historical_165.py normative_historical_portal_165.py normative_provenance_165.py ./
ENV PORT=8000
COPY public_normative_bridge_165.py /app/public_normative_bridge_165.py
COPY public_juris_bridge_165.py /app/public_juris_bridge_165.py
COPY public_legislative_sources_165.py /app/public_legislative_sources_165.py
COPY public_normative_archive_165.py /app/public_normative_archive_165.py

COPY documentary_anchors_165.py documentary_authority_165.py documentary_binding_guard_165.py documentary_classification_165.py documentary_concordance_165.py documentary_context_bridge_165.py documentary_contextual_resolution_165.py documentary_contextual_structure_165.py documentary_engine_bridge_165.py documentary_instrument_scope_165.py documentary_legislative_structure_165.py documentary_normative_adapter_165.py documentary_optical_recovery_165.py documentary_output_guard_165.py documentary_reconstruction_165.py documentary_registry_bridge_165.py documentary_request_auth_165.py documentary_resolution_165.py documentary_secure_context_165.py documentary_selection_165.py documentary_source_binding_165.py documentary_spatial_evidence_165.py documentary_tolerant_resolution_165.py ./
CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-10000}"]
