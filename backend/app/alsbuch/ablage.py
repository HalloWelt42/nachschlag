"""Ablage der fertigen Bücher (WIKI-45): je Thema ein Ordner unter Bücher in der Ablage der App (Kellerwolke oder
Datenordner, WIKI-11, `appkern.ablage`), darin EPUB und PDF je Vorlage. Eine vorhandene Datei bekommt einen neuen
Stand; Löschen geht in der Kellerwolke in den Papierkorb. Gemerkt wird je Datei ihr Pfad in der Ablage.

Ordner und Datei gehören genau einem Konto, Thema und einer Vorlage (WIKI-119, `ablagepfade.py`): ein Nachbau ersetzt nur
die eigene Datei, und eine Datei, die einem anderen Buch gehört, wird weder geöffnet noch gelöscht."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable, Iterable
from dataclasses import dataclass

from appkern.ablage import Ablage, AblageFehler, Eintrag

from ..ablagepfade import Ablagepfade, Gegenstand, ordnername

ORDNER = "Bücher"
#: so begannen Pfade vor WIKI-11 (voller Pfad in der Kellerwolke, Apps/<App>/...); sie gelten weiter
_FRUEHER = "Apps/"

__all__ = ["AblageFehler", "Buchablage", "ORDNER"]


@dataclass(frozen=True)
class Buchdatei:
    """Eine Datei eines Buchs: wem sie gehört und wo sie nach dem Stand am Buch liegt."""
    konto: str
    thema: str
    vorlage: str
    format: str
    pfad: str = ""

    @property
    def gegenstand(self) -> Gegenstand:
        return Gegenstand(self.konto, "buch", json.dumps([self.thema, self.vorlage, self.format]))


def _ordner_von(konto: str, thema: str) -> Gegenstand:
    return Gegenstand(konto, "buchordner", thema)


def _ohne_zweig(pfad: str) -> str:
    """Ein früher gemerkter voller Pfad der Kellerwolke (Apps/<App>/...) als Pfad in der Ablage."""
    return pfad.split("/", 2)[2] if pfad.startswith(_FRUEHER) and pfad.count("/") >= 2 else pfad


class Buchablage:
    def __init__(self, ablage: Callable[[], Ablage], pfade: Ablagepfade) -> None:
        self._ablage, self._pfade = ablage, pfade

    async def bestand_uebernehmen(self, dateien: Iterable[Buchdatei]) -> None:
        """Dateien aus der Zeit vor WIKI-119 ihren Büchern zuordnen; `dateien`: jüngstes Buch zuerst. Nannten mehrere
        Bücher denselben Pfad, liegt dort das zuletzt gebaute: ihm gehört die Datei."""
        dateien = list(dateien)
        besitzer: dict[str, Buchdatei] = {}
        for d in dateien:
            besitzer.setdefault(_ohne_zweig(d.pfad), d)
        await self._pfade.uebernehmen("buch", [(d.gegenstand, pfad) for pfad, d in besitzer.items()])
        ordner = {(_ordner_von(d.konto, d.thema), _ohne_zweig(d.pfad).rsplit("/", 1)[0]): None for d in dateien}
        await self._pfade.uebernehmen("buchordner", list(ordner))

    async def ordner(self) -> str:
        """Der Ordner aller Bücher, wie Menschen ihn finden."""
        return await self._ablage().ort(ORDNER)

    async def ordner_des_themas(self, konto: str, thema: str, titel: str) -> str:
        """Wo die Bücher eines Themas liegen; vor dem ersten Buch: wo sie nach dem Titel hinkommen."""
        vergeben = await self._pfade.pfad(_ordner_von(konto, thema))
        return await self._ablage().ort(vergeben or f"{ORDNER}/{ordnername(titel)}")

    async def ablegen(self, datei: Buchdatei, titel: str, vorlage_titel: str, daten: bytes, art: str) -> str:
        """Schreibt die Datei und gibt ihren Pfad in der Ablage zurück (zum Merken am Buch)."""
        ablage = self._ablage()
        ordner = await self._pfade.vergeben(ablage, _ordner_von(datei.konto, datei.thema), f"{ORDNER}/{ordnername(titel)}")
        pfad = await self._pfade.vergeben(ablage, datei.gegenstand, f"{ordner}/{ordnername(titel)} - {ordnername(vorlage_titel)}",
                                          f".{datei.format}")
        return (await ablage.schreiben(pfad, daten, inhaltstyp=art)).pfad

    async def _eigene(self, datei: Buchdatei) -> bool:
        return await self._pfade.pfad(datei.gegenstand) == _ohne_zweig(datei.pfad)

    @staticmethod
    async def _finden(ablage: Ablage, pfad: str) -> Eintrag | None:
        e = await ablage.finden(pfad)
        return e if e is not None or _ohne_zweig(pfad) == pfad else await ablage.finden(_ohne_zweig(pfad))

    async def oeffnen(self, datei: Buchdatei) -> AsyncIterator[bytes]:
        """Den Inhalt einer Datei zum Lesen in Stücken; fehlt sie, gleich AblageFehler (nicht erst beim Lesen)."""
        if not await self._eigene(datei):
            raise AblageFehler("Unter diesem Namen liegt inzwischen ein anderes Buch. Einmal nachbauen legt dieses wieder ab.")
        ablage = self._ablage()
        e = await self._finden(ablage, datei.pfad)
        if e is None:
            raise AblageFehler(f"Die Datei liegt nicht mehr in der Ablage ({ablage.name})")
        return ablage.lesen(e.kennung)

    async def loeschen(self, datei: Buchdatei) -> None:
        """Löscht die Datei (in der Kellerwolke: in den Papierkorb); fehlt sie schon oder gehört sie einem anderen Buch,
        ist nichts zu tun."""
        if not await self._eigene(datei):
            return
        ablage = self._ablage()
        e = await self._finden(ablage, datei.pfad)
        if e is not None:
            await ablage.loeschen(e.kennung)
        await self._pfade.freigeben(datei.gegenstand)
