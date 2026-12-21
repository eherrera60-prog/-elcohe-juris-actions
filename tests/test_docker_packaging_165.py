"""Regression safeguards for explicit Docker module packaging."""

import ast
import shlex
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def dockerfile_text():
    return (ROOT / "Dockerfile").read_text(
        encoding="utf-8"
    )


def packaged_files():
    """Inspect the current explicit, single-stage COPY layout."""
    files = set()

    for raw in dockerfile_text().splitlines():
        line = raw.strip()

        if not line.startswith("COPY "):
            continue

        parts = shlex.split(line)

        assert len(parts) >= 3, line

        sources = parts[1:-1]
        destination = parts[-1]

        for source in sources:
            path = ROOT / source

            assert path.is_file(), (
                f"Docker COPY source missing: {source}"
            )

            if destination in {"./", ".", "/app/"}:
                files.add(Path(source).name)
            elif destination.startswith("/app/"):
                files.add(Path(destination).name)

    return files


def local_dependencies(filename):
    """Find absolute imports of repository-root Python modules."""
    tree = ast.parse(
        (ROOT / filename).read_text(encoding="utf-8"),
        filename=filename,
    )

    modules = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name.split(".")[0])

        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                modules.add(node.module.split(".")[0])

    return {
        module + ".py"
        for module in modules
        if (ROOT / (module + ".py")).is_file()
    }


def test_documentary_anchors_are_packaged():
    assert "documentary_anchors_165.py" in packaged_files()


def test_generation_engine_is_packaged():
    assert "legal_generation_165.py" in packaged_files()


def test_generation_local_dependencies_are_packaged():
    files = packaged_files()

    pending = [
        "legal_generation_165.py",
        "documentary_anchors_165.py",
    ]

    visited = set()

    while pending:
        filename = pending.pop()

        if filename in visited:
            continue

        visited.add(filename)

        assert filename in files, (
            f"Missing packaged module: {filename}"
        )

        dependencies = local_dependencies(filename)

        missing = dependencies - files

        assert not missing, (
            f"{filename}: missing Docker dependencies "
            f"{sorted(missing)}"
        )

        pending.extend(dependencies - visited)


def test_generation_import_smoke_check_is_present():
    text = dockerfile_text()

    expected = (
        'RUN python -c "import documentary_anchors_165; '
        'import legal_generation_165"'
    )

    assert text.count(expected) == 1

    assert text.index(expected) > text.index(
        "COPY legal_audit_165.py legal_generation_165.py "
        "documentary_anchors_165.py ./"
    )

    assert text.index(expected) < text.index("CMD [")


def test_production_entrypoint_is_preserved():
    expected = (
        'CMD ["sh", "-c", '
        '"exec uvicorn app:app --host 0.0.0.0 '
        '--port ${PORT:-10000}"]'
    )

    assert dockerfile_text().count(expected) == 1
