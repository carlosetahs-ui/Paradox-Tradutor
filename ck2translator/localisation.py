"""Operações de localisation comuns aos formatos dos jogos suportados."""
from __future__ import annotations

from pathlib import Path
from re import Pattern

from . import ck2loc, ck3loc, eu4loc
from .profiles import get_profile

_FORMATS = {"ck2": ck2loc, "eu4": eu4loc, "ck3": ck3loc}


def read(path: Path, game: str, *, ignore_invalid: bool = False, data: bytes | None = None):
    path = Path(path)
    game = get_profile(game).id
    loc_file = _FORMATS[game].LocFile
    if data is None:
        data = path.read_bytes()
    if loc_file is ck2loc.LocFile:
        return loc_file.from_bytes(path, data)
    return loc_file.from_bytes(path, data, ignore_invalid=ignore_invalid)


def token_pattern(game: str) -> Pattern[str]:
    return _FORMATS[get_profile(game).id].TOKEN_RE


def source_entries(loc, language: str, *, destination=None):
    """Produz (linha, texto), somente para entradas traduzíveis do idioma escolhido."""
    lines = loc.lines if destination is None else destination.lines
    for original, line in zip(loc.lines, lines, strict=True):
        if original.is_entry and original.key:
            value = cell(loc, original, language)
            if value is not None and value.strip():
                yield line, value


def cell(loc, line, language: str) -> str | None:
    if isinstance(loc, ck2loc.LocFile):
        index = loc.columns[language]
        return line.fields[index] if len(line.fields) > index else None
    return line.value if line.language == language else None


def set_translation(loc, line, languages: list[str], value: str) -> None:
    if isinstance(loc, ck2loc.LocFile):
        indexes = [loc.columns[name] for name in languages]
        if any(index >= len(line.fields) or
               (index == len(line.fields) - 1 and line.fields[index].strip().lower() == "x")
               for index in indexes):
            raise ValueError("coluna de destino ausente ou ocupada pelo marcador final x; estrutura preservada")
        for index in indexes:
            loc.set_cell(line, index, value)
    elif line.language in languages:
        loc.set_value(line, value)
    else:
        raise ValueError("idioma de destino diferente do cabeçalho original")


def hard_problems(src: str, dst: str, game: str) -> list[str]:
    return _FORMATS[get_profile(game).id].hard_problems(src, dst)


def compare(src, dst, source_language: str, target_languages: list[str]) -> list[str]:
    if isinstance(src, ck2loc.LocFile):
        return ck2loc.compare(src, dst, {src.columns[name] for name in target_languages},
                              src.columns[source_language])
    return eu4loc.compare(src, dst, set(target_languages), source_language)
