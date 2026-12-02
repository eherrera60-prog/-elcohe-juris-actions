
"""Procesamiento normativo local mediante OCR."""
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

from normative_engine_165 import (
    extract_pages,
    MAX_BYTES,
    MAX_PAGES,
)


def process_local_document(path, selected_pages=None):
    path = Path(path)

    if path.stat().st_size > MAX_BYTES:
        raise ValueError("DOCUMENT_TOO_LARGE")

    data = path.read_bytes()
    pages = extract_pages(data)

    if len(pages) > MAX_PAGES:
        raise ValueError("PAGE_LIMIT_EXCEEDED")

    selected = (
        set(selected_pages)
        if selected_pages is not None
        else set(range(1, len(pages) + 1))
    )

    if not selected or not selected.issubset(
        range(1, len(pages) + 1)
    ):
        raise ValueError("INVALID_PAGE_SELECTION")

    output = []

    with tempfile.TemporaryDirectory() as directory:
        for page in pages:
            number = page["page"]

            if number not in selected:
                continue

            text = page["text"].strip()
            method = "DIRECT_TEXT"

            if len(text) < 80:
                for command in ("pdftoppm", "tesseract"):
                    if not shutil.which(command):
                        raise RuntimeError(
                            "OCR_TOOL_UNAVAILABLE:" + command
                        )

                prefix = Path(directory) / f"page-{number}"

                subprocess.run([
                    "pdftoppm",
                    "-f", str(number),
                    "-l", str(number),
                    "-r", "300",
                    "-gray",
                    "-png",
                    "-singlefile",
                    str(path.resolve()),
                    str(prefix),
                ], check=True, capture_output=True, timeout=60)

                image = prefix.with_suffix(".png")

                result = subprocess.run([
                    "tesseract",
                    str(image),
                    "stdout",
                    "-l", "spa",
                    "--psm", "6",
                ], check=True, capture_output=True,
                    text=True, timeout=120)

                text = result.stdout.strip()
                method = "OCR_SPA"

                image.unlink()

            output.append({
                "page": number,
                "text": text,
                "extraction_method": method,
                "text_available": bool(text),
                "review_required": True,
            })

    return {
        "status": "LOCAL_DOCUMENT_PROCESSED",
        "sha256": hashlib.sha256(data).hexdigest(),
        "document_size": len(data),
        "page_count": len(pages),
        "processed_page_count": len(output),
        "complete_document_processed": (
            len(output) == len(pages)
        ),
        "source_type": "ADMINISTRATOR_SUPPLIED",
        "official_source_verified": False,
        "instrument_identity_verified": False,
        "article_verified": False,
        "vigency_verified": False,
        "review_required": True,
        "pages": output,
    }
