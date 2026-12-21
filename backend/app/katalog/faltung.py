"""Schreibweisen zusammenführen (HELF-541): ein Etikett wird gefaltet, gleich gefaltete Etiketten sind eines. Groß und
Klein, Umlaute wie ihr Grundlaut (ß wie ss), Bindestrich, Unterstrich, Schrägstrich und Punkt wie Leerzeichen, eine
angehängte Fassungsnummer fällt weg (`java-8` wie `java`, `python3` wie `python`), einfache Mehrzahl wie Einzahl
(`plugins` wie `plugin`, `Städte` bleibt, die deutschen Formen führen die Synonyme)."""

from __future__ import annotations

import re
import unicodedata

_ZEICHEN = str.maketrans({"ß": "ss", "_": " ", "-": " ", "/": " ", ".": " ", "·": " ", "&": " und ", "+": " plus "})
_FASSUNG = re.compile(r"(?:\s*v?\d+(?:\s\d+)*)$")
_LEER = re.compile(r"\s+")
#: englische Mehrzahl, die sicher auf -s endet (nicht -ss, -us, -is)
_MEHRZAHL = re.compile(r"(?<=[a-z]{3})(?<![sui])s$")


def falten(etikett: str) -> str:
    """Das gefaltete Etikett; leer, wenn nichts Lesbares übrig bleibt."""
    zerlegt = unicodedata.normalize("NFKD", etikett.casefold().translate(_ZEICHEN))
    text = _LEER.sub(" ", "".join(z for z in zerlegt if not unicodedata.combining(z))).strip()
    ohne = _FASSUNG.sub("", text).strip()
    text = ohne or text                                   # nur eine Zahl (etwa "2024") bleibt, wie sie ist
    return " ".join(_MEHRZAHL.sub("", w) for w in text.split(" "))
