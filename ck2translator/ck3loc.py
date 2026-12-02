"""Dialeto de localização do CK3 e validação de suas marcações."""
from __future__ import annotations

import re

from . import eu4loc
from .ck2loc import has_meaningful_text

# Uma expressão pode conter colchetes dentro de um parâmetro entre aspas.
_ARG = r"'(?:[^'\\\r\n]|\\[^\r\n])*'"
_EXPRESSION = rf"\[(?:{_ARG}|\\[^\r\n]|[^\[\]'\\\r\n])*\]"
_REFERENCE = r"\$[^$\s]+\$"
_STYLE = rf"[A-Za-z_][\w-]*(?::(?:\{{[^{{}}\r\n]*\}}|{_REFERENCE}|{_EXPRESSION}|[\w.-]+))?"
_FORMAT = rf"#(?:!|{_STYLE}(?:;{_STYLE})* ?)"
TOKEN_RE = re.compile(
    rf"\[\[|\$\$|##|{_EXPRESSION}|{_REFERENCE}|{_FORMAT}"
    r"|@[\w.-]+!|§[A-Za-z!]?|£[^£\s]+£|\{[^{}\r\n]*\}|\\[^\r\n]"
)
_FORMAT_RE = re.compile(_FORMAT)


def hard_problems(src: str, dst: str) -> list[str]:
    problems = eu4loc.hard_problems(src, dst, token_re=TOKEN_RE)
    if problems:
        return problems

    # Filtra tokens já reconhecidos para ignorar marcações dentro de expressões.
    original, translated = ([match for match in TOKEN_RE.finditer(text)
                             if _FORMAT_RE.fullmatch(match.group())] for text in (src, dst))
    if [match.group() for match in original] != [match.group() for match in translated]:
        return ["ordem das marcações de formatação CK3 mudou"]

    for index, (start, restored) in enumerate(zip(original, translated)):
        if start.group() == "#!":
            continue
        next_tag = index + 1
        end = original[next_tag].start() if next_tag < len(original) else len(src)
        restored_end = translated[next_tag].start() if next_tag < len(translated) else len(dst)
        source_part = src[start.end():end]
        translated_part = dst[restored.end():restored_end]
        if sorted(TOKEN_RE.findall(source_part)) != sorted(TOKEN_RE.findall(translated_part)):
            return ["códigos entraram ou saíram de um trecho formatado do CK3"]
        if (has_meaningful_text(source_part, TOKEN_RE)
                and not has_meaningful_text(translated_part, TOKEN_RE)):
            return ["texto de um trecho formatado do CK3 desapareceu"]
    return []


class LocFile(eu4loc.LocFile):
    game_label = "CK3"
    hard_problems = staticmethod(hard_problems)
