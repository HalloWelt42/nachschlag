"""Anbindung der Bedeutungssuche an den Fundus (HELF-542): in welchen Büchern sie sucht und wo jedes liegt.

Der Fundus bettet jedes ZIM-Buch als eigene Quelle in eine eigene Sammlung ein und nennt sie unter `/api/v1/zimbuecher`:
je Buch den Dateinamen ohne Datum (`buch`), seinen Zustand und den Ort (Sammlung, Vorsilbe der Herkunft). Durchsuchbar
ist ein Buch, sobald es einen Ort hat und nicht aus ist ("ruht" heißt nur: nichts kommt dazu). Nachschlag ordnet es über
den Dateinamen der jüngsten Fassung in seiner Bibliothek zu; Bücher, die es nicht hat, bleiben draußen, ihre Treffer
könnte niemand öffnen. Einstellungen braucht das nicht mehr (früher Sammlung, Vorsilbe und Buch, WIKI-56).

Der Abgleich läuft im Hintergrund (WIKI-86): beim Start, nach jedem Neuaufbau der Zugänge, dann alle zehn Minuten. Bis
zum ersten Abgleich und ohne Fundus sucht Nachschlag nur im Index; antwortet der Fundus nicht, gilt der letzte Stand."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from appkern.app import Begleiter
from appkern.verbund import Verbund, VerbundFehler

logger = logging.getLogger(__name__)

TAKT_S = 600.0
AUS = "aus"                                 # Zustand eines Buchs im Fundus, dessen Bestand nicht mehr gilt


@dataclass(frozen=True)
class Buchort:
    """Ein Buch der Bibliothek, wie der Fundus es eingebettet hält."""
    kennung: str        # Kennung in Nachschlag: jüngste Fassung des Buchs
    sammlung: str       # Sammlung im Fundus
    vorsilbe: str       # Herkunft der Treffer: Vorsilbe, dahinter der Pfad im Buch


class Bedeutungsanbindung(Begleiter):
    def __init__(self, verbund: Callable[[], Verbund], adresse: Callable[[], str],
                 kennung_zum_buch: Callable[[str], Awaitable[str]], takt_s: float = TAKT_S) -> None:
        """`kennung_zum_buch(buch)`: Kennung der jüngsten Fassung zum Dateinamen ohne Datum, leer ohne ein solches Buch."""
        self._verbund, self._adresse, self._kennung = verbund, adresse, kennung_zum_buch
        self._takt_s = takt_s
        self._orte: list[Buchort] = []
        self._aufgabe: asyncio.Task | None = None
        self._anstoss = asyncio.Event()          # neu abgleichen, ohne den Takt abzuwarten (etwa nach neuen Zugängen)
        self._abgeglichen = False                # der erste Abgleich ist durch

    def orte(self) -> list[Buchort]:
        return list(self._orte)

    # --- Abgleich mit dem Fundus -------------------------------------------------------------------------------------

    async def abgleichen(self) -> None:
        if not self._adresse().strip():
            self._orte = []
            return
        try:
            antwort = await self._verbund().anfrage("GET", self._adresse(), "/api/v1/zimbuecher")
            buecher = antwort.json().get("buecher", [])
        except (VerbundFehler, ValueError) as f:
            logger.info("Bedeutungssuche: Fundus für den Abgleich nicht erreichbar (%s)", getattr(f, "meldung", f))
            return
        orte: list[Buchort] = []
        for b in buecher:
            ort = b.get("ort") or {}
            sammlung, vorsilbe = ort.get("sammlung") or "", ort.get("vorsilbe") or ""
            if b.get("zustand") == AUS or not sammlung or not vorsilbe:
                continue
            if kennung := await self._kennung(b.get("buch") or ""):
                orte.append(Buchort(kennung=kennung, sammlung=sammlung, vorsilbe=vorsilbe))
        self._orte = orte

    async def _takt(self) -> None:
        """Gleicht ab, dann wieder nach dem Takt oder sobald etwas anstößt; ein Anstoß während eines Abgleichs gilt für
        den nächsten, einer davor erledigt sich mit ihm."""
        while True:
            self._anstoss.clear()
            try:
                await self.abgleichen()
            except Exception:  # noqa: BLE001 - die Anbindung versucht es zum nächsten Takt wieder
                logger.exception("Bedeutungssuche: Abgleich gescheitert")
            self._abgeglichen = True
            try:
                await asyncio.wait_for(self._anstoss.wait(), self._takt_s)
            except TimeoutError:
                pass

    async def starten(self) -> None:
        self._aufgabe = asyncio.create_task(self._takt(), name="bedeutungsanbindung")

    async def verbunden(self) -> None:
        """Neue Zugänge: bald neu abgleichen. Beim Start nicht, dort stehen die Zugänge vor dem ersten Abgleich fest."""
        if self._abgeglichen:
            self._anstoss.set()

    def anstossen(self) -> None:
        """Bald neu abgleichen, etwa nachdem ein Buch im Fundus geschaltet wurde."""
        self._anstoss.set()

    async def stoppen(self) -> None:
        if self._aufgabe:
            self._aufgabe.cancel()
