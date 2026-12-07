
import shutil
import subprocess
import tempfile
import time
from pathlib import Path


def available():
    return bool(
        shutil.which("tesseract")
        and shutil.which("pdftoppm")
    )


def recover_scanned_pages(pdf, pages):
    if not available():
        return {
            "status": "OCR_ENGINE_UNAVAILABLE",
            "pages": pages
        }

    missing = [
        p["page"] for p in pages
        if not p["text"].strip()
    ]

    if len(missing) > 60:
        return {
            "status": "OCR_PAGE_LIMIT_EXCEEDED",
            "pages": pages
        }

    deadline = time.monotonic() + 120
    recovered = []

    with tempfile.TemporaryDirectory(
        prefix="elcohe-ocr-"
    ) as folder:

        root = Path(folder)
        source = root / "document.pdf"
        source.write_bytes(pdf)

        for page in pages:
            item = dict(page)

            if item["text"].strip():
                item["extraction_method"] = "DIRECT_TEXT"
                recovered.append(item)
                continue

            remaining = deadline - time.monotonic()

            if remaining <= 0:
                return {
                    "status": "OCR_TIMEOUT",
                    "pages": pages
                }

            prefix = root / "page"

            try:
                subprocess.run(
                    [
                        "pdftoppm",
                        "-f", str(item["page"]),
                        "-l", str(item["page"]),
                        "-r", "180",
                        "-scale-to", "2400",
                        "-singlefile", "-png",
                        str(source), str(prefix)
                    ],
                    check=True,
                    capture_output=True,
                    timeout=min(20, remaining)
                )

                remaining = deadline - time.monotonic()

                if remaining <= 0:
                    return {
                        "status": "OCR_TIMEOUT",
                        "pages": pages
                    }

                result = subprocess.run(
                    [
                        "tesseract",
                        str(prefix) + ".png",
                        "stdout", "-l", "spa",
                        "--psm", "3"
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=min(25, remaining)
                )

            except subprocess.TimeoutExpired:
                return {
                    "status": "OCR_TIMEOUT",
                    "pages": pages
                }

            except (OSError, subprocess.CalledProcessError):
                return {
                    "status": "OCR_PROCESSING_FAILED",
                    "pages": pages
                }

            item["text"] = result.stdout.strip()
            item["extraction_method"] = "OCR_SPA"

            if not item["text"]:
                return {
                    "status": "OCR_EMPTY_PAGE",
                    "page": item["page"],
                    "pages": pages
                }

            recovered.append(item)

    return {
        "status": "OCR_COMPLETED",
        "pages": recovered,
        "ocr_pages": missing
    }
