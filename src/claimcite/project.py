"""Find the bibliography, .aux, and .bbl files of a LaTeX project."""

from __future__ import annotations

import re
from pathlib import Path


def _tex_files(root: Path) -> list[Path]:
    return [
        path for path in sorted(root.rglob("*.tex"))
        if not any(part.startswith(".") for part in path.relative_to(root).parts)
    ]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def main_tex(root: Path) -> Path | None:
    """The file with \\documentclass. main.tex wins a tie."""
    found = [path for path in _tex_files(root) if "\\documentclass" in _read(path)]
    if not found:
        return None
    for path in found:
        if path.name == "main.tex":
            return path
    with_body = [path for path in found if "\\begin{document}" in _read(path)]
    return (with_body or found)[0]


def _resolve(name: str, bases: list[Path], suffix: str) -> Path | None:
    name = name.strip()
    if not name:
        return None
    candidates = [name] if name.endswith(suffix) else [name + suffix, name]
    for base in bases:
        for candidate in candidates:
            path = (base / candidate).resolve()
            if path.is_file():
                return path
    return None


def resolve_given(value: str | Path, root: Path) -> Path:
    """A path from the command line or config: as given, else under the paper."""
    path = Path(value).expanduser()
    if path.exists() or path.is_absolute():
        return path.resolve()
    return (root / path).resolve()


def bib_files(root: Path, given: list[str | Path] | None = None) -> list[Path]:
    """The .bib files the paper uses.

    Explicit paths win. Otherwise read \\bibliography{a,b} and
    \\addbibresource{x.bib} from the sources. Otherwise every .bib under root.
    """
    if given:
        paths = [resolve_given(value, root) for value in given]
        missing = [str(path) for path in paths if not path.is_file()]
        if missing:
            raise SystemExit("Bibliography file not found: " + ", ".join(missing))
        return paths
    named: list[Path] = []
    for tex in _tex_files(root):
        text = re.sub(r"(?<!\\)%.*", "", _read(tex))
        names = []
        for match in re.finditer(r"\\bibliography\s*\{([^}]+)\}", text):
            names.extend(match.group(1).split(","))
        for match in re.finditer(r"\\addbibresource\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}", text):
            names.append(match.group(1))
        for name in names:
            path = _resolve(name, [tex.parent, root], ".bib")
            if path and path not in named:
                named.append(path)
    if named:
        return named
    top = sorted(root.glob("*.bib"))
    if top:
        return top
    return [
        path for path in sorted(root.rglob("*.bib"))
        if not any(part.startswith(".") for part in path.relative_to(root).parts)
    ]


def _beside_main(root: Path, main: Path | None, suffix: str, marker: str) -> Path | None:
    if main is not None:
        path = main.with_suffix(suffix)
        if path.is_file():
            return path
    path = root / ("main" + suffix)
    if path.is_file():
        return path
    for path in sorted(root.glob("*" + suffix)):
        if marker in _read(path):
            return path
    return None


def aux_file(root: Path, main: Path | None, given: str | Path | None = None) -> Path | None:
    if given:
        path = resolve_given(given, root)
        if not path.is_file():
            raise SystemExit(f"Aux file not found: {path}")
        return path
    return _beside_main(root, main, ".aux", "\\bibcite")


def bbl_file(root: Path, main: Path | None, given: str | Path | None = None) -> Path | None:
    if given:
        path = resolve_given(given, root)
        if not path.is_file():
            raise SystemExit(f"Bbl file not found: {path}")
        return path
    return _beside_main(root, main, ".bbl", "\\")
