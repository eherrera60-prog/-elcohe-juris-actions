"""Single fail-closed gate for external documentary output."""
from collections.abc import Mapping
import math
from documentary_classification_165 import require_external_classification

FORBIDDEN_KEYS = frozenset({
    "documentary_extension", "documentary_text", "documentary_candidates",
    "registered_binding", "request_nonce", "evidence_nonce", "authentication_tag",
    "complementary_documentary_sources", "complementary_boundary_status",
})

def require_safe_output(value):
    active = set()
    def walk(node, depth):
        if depth > 64:
            raise PermissionError("DOCUMENTARY_OUTPUT_DEPTH_EXCEEDED")
        if isinstance(node, (Mapping, list, tuple)):
            ident = id(node)
            if ident in active:
                raise PermissionError("DOCUMENTARY_OUTPUT_CYCLE")
            active.add(ident)
            try:
                if isinstance(node, Mapping):
                    for key in node:
                        if not isinstance(key, str):
                            raise PermissionError("INVALID_OUTPUT_KEY")
                        if key in FORBIDDEN_KEYS:
                            raise PermissionError("RESTRICTED_DOCUMENTARY_OUTPUT")
                    if "visibility" in node:
                        visibility = node["visibility"]
                        if not isinstance(visibility, str) or visibility not in ("GENERAL", "PUBLIC"):
                            raise PermissionError("UNKNOWN_OR_RESTRICTED_VISIBILITY")
                    if "external_transfer_authorized" in node and node["external_transfer_authorized"] is not True:
                        raise PermissionError("DOCUMENTARY_TRANSFER_FORBIDDEN")
                    if "reference_kind" in node:
                        kind = node["reference_kind"]
                        if not isinstance(kind, str) or not kind.strip():
                            raise PermissionError("INVALID_DOCUMENTARY_REFERENCE_KIND")
                        if "RESTRICTED" in kind.upper():
                            raise PermissionError("RESTRICTED_DOCUMENTARY_REFERENCE")
                        if "DOCUMENTARY" in kind.upper():
                            require_external_classification(node)
                    children = node.values()
                else:
                    children = node
                for item in children:
                    walk(item, depth + 1)
            finally:
                active.remove(ident)
        elif node is not None and type(node) not in (str, int, float, bool):
            raise PermissionError("INVALID_OUTPUT_VALUE")
        elif type(node) is float and not math.isfinite(node):
            raise PermissionError("INVALID_OUTPUT_VALUE")
    walk(value, 0)
    return True
