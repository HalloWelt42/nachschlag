"""Grundgerüst des Katalogs je Art (HELF-541): Oberkategorien und erste Unterkategorien aus `grundgeruest/<art>.toml`.
Darunter wächst der Katalog aus dem, was die Bücher mitbringen."""

from __future__ import annotations

import tomllib
from functools import cache
from pathlib import Path

from pydantic import BaseModel, Field

from ..modell.buch import Art

ORDNER = Path(__file__).parent / "grundgeruest"


class Vorgabe(BaseModel):
    """Eine Kategorie des Grundgerüsts"""

    kennung: str = Field(pattern=r"^[a-z0-9_]+$")
    name: str
    symbol: str = ""
    synonyme: list[str] = []
    unter: list[Vorgabe] = []


class Grundgeruest(BaseModel):
    kategorie: list[Vorgabe]


@cache
def grundgeruest(art: Art) -> Grundgeruest:
    """Das Grundgerüst der Art; ohne Datei eine einzige Oberkategorie "Allgemein"."""
    datei = ORDNER / f"{art}.toml"
    if not datei.exists():
        return Grundgeruest(kategorie=[Vorgabe(kennung="allgemein", name="Allgemein", symbol="fa-shapes")])
    return Grundgeruest.model_validate(tomllib.loads(datei.read_text(encoding="utf-8")))
