"""Wem welcher Pfad in der Ablage gehört (WIKI-118, WIKI-119): die eine Stelle, die Dateinamen für Notizen, Themen,
Sammlungen und Bücher vergibt.

Ein Dateiname entsteht aus einem Titel und bleibt deshalb lesbar. Titel sind aber nicht eindeutig: zwei Konten, zwei
Artikel gleichen Titels oder "A/B" und "A:B" ergäben dieselbe Datei. Darum merkt sich diese Tabelle je Konto und
Gegenstand einen Pfad. Ist der Wunschname schon vergeben oder liegt dort eine Datei, die niemandem zugeordnet ist,
bekommt der neue Gegenstand eine Nummer dahinter. Einmal vergeben, bleibt der Pfad, auch wenn sich der Titel ändert."""

from __future__ import annotations

import asyncio
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from appkern.ablage import Ablage
from appkern.app.begleiter import Begleiter
from appkern.datenbank import Datenbank

Art = Literal["notizen", "thema", "sammlung", "buchordner", "buch"]

STUFEN = ["""
CREATE TABLE ablagepfade (
  konto TEXT NOT NULL, art TEXT NOT NULL, gegenstand TEXT NOT NULL, pfad TEXT NOT NULL,
  vergleich TEXT NOT NULL UNIQUE,
  PRIMARY KEY (konto, art, gegenstand));
CREATE TABLE ablagepfade_uebernommen (art TEXT PRIMARY KEY);
"""]


@dataclass(frozen=True)
class Gegenstand:
    """Was eine Datei oder einen Ordner in der Ablage hat: ein Artikel mit Notizen, ein Thema, ein Buch."""
    konto: str
    art: Art
    kennung: str


def ordnername(titel: str) -> str:
    """Ein Titel als Name in der Ablage: ohne Schrägstriche und Steuerzeichen, Leerraum zusammengefasst."""
    return re.sub(r"\s+", " ", re.sub(r"[/\\:\x00-\x1f]", " ", titel)).strip() or "Sammlung"


def _vergleich(pfad: str) -> str:
    """Pfade gelten als gleich, wenn ein Dateisystem sie gleich behandeln kann (Groß und Klein, zerlegte Umlaute)."""
    return unicodedata.normalize("NFC", pfad).casefold()


def _mit_nummer(pfad: str, nummer: int, endung: str) -> str:
    return pfad + endung if nummer == 1 else f"{pfad} ({nummer}){endung}"


class Ablagepfade(Begleiter):
    def __init__(self, db: Datenbank) -> None:
        self._db = db
        self._einzeln = asyncio.Lock()               # Nachsehen und Vergeben gehören zusammen

    async def starten(self) -> None:
        await self._db.einrichten("nachschlag_ablagepfade", STUFEN)

    async def pfad(self, g: Gegenstand) -> str | None:
        """Der vergebene Pfad, oder None."""
        z = await self._db.zeile("SELECT pfad FROM ablagepfade WHERE konto=? AND art=? AND gegenstand=?",
                                 (g.konto, g.art, g.kennung))
        return z["pfad"] if z else None

    async def vergeben(self, ablage: Ablage, g: Gegenstand, wunsch: str, endung: str = "") -> str:
        """Der Pfad des Gegenstands; beim ersten Mal der Wunsch (ohne Endung) oder der nächste freie Name danach."""
        async with self._einzeln:
            if (schon := await self.pfad(g)) is not None:
                return schon
            nummer = 1
            while True:
                pfad = _mit_nummer(wunsch, nummer, endung)
                if await self._frei(pfad) and await ablage.finden(pfad) is None and await self._eintragen(g, pfad):
                    return pfad
                nummer += 1

    async def freigeben(self, g: Gegenstand) -> None:
        """Den Pfad vergessen, wenn es den Gegenstand und seine Datei nicht mehr gibt."""
        await self._db.ausfuehren("DELETE FROM ablagepfade WHERE konto=? AND art=? AND gegenstand=?", (g.konto, g.art, g.kennung))

    async def uebernehmen(self, art: Art, bestand: Iterable[tuple[Gegenstand, str]]) -> None:
        """Einmal je Art: Dateien aus der Zeit vor dieser Tabelle ihren Besitzern zuordnen. Beanspruchen mehrere denselben
        Pfad, bekommt ihn keiner: die Datei bleibt liegen, wie sie ist, und jeder schreibt künftig seine eigene."""
        if await self._db.zeile("SELECT 1 AS ja FROM ablagepfade_uebernommen WHERE art=?", (art,)):
            return
        liste = list(bestand)
        wie_oft = Counter(_vergleich(pfad) for _, pfad in liste)
        for g, pfad in liste:
            if wie_oft[_vergleich(pfad)] == 1:
                await self._eintragen(g, pfad)
        await self._db.ausfuehren("INSERT OR IGNORE INTO ablagepfade_uebernommen (art) VALUES (?)", (art,))

    async def _frei(self, pfad: str) -> bool:
        return await self._db.zeile("SELECT 1 AS ja FROM ablagepfade WHERE vergleich=?", (_vergleich(pfad),)) is None

    async def _eintragen(self, g: Gegenstand, pfad: str) -> bool:
        return await self._db.ausfuehren(
            "INSERT INTO ablagepfade (konto, art, gegenstand, pfad, vergleich) VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
            (g.konto, g.art, g.kennung, pfad, _vergleich(pfad))) > 0
