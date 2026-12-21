"""Der Job "Kategorien ordnen" (HELF-541, docs/KATEGORIEN.md): ordnet die Seiten einer Fassung in den Katalog ihrer Art.

Er läuft von selbst. Alle zehn Minuten sieht ein Begleiter nach, welche Bücher einen eigenen Index haben und noch nicht
oder nicht mehr passend eingeordnet sind: neue Fassung, neu gebauter Index (anderer Zeitstempel) oder ein geändertes
Grundgerüst bzw. eine neue Fassung der Einordnung (anderer Fingerabdruck). Für jedes reiht er einen Auftrag ein; es
läuft immer nur einer. Ein Auftrag arbeitet in Stücken und schreibt nach jedem Stück den Stand in die Ablage. Nach
Abbruch oder Neustart setzt er dort fort. Fassungen, die nicht mehr gelten (gelöscht, ins Archiv ersetzt, Thema eines
Bündels), nimmt der Begleiter aus dem Katalog; Entscheidungen des Nutzers bleiben, sie gelten für das Buch.

Woher die Ordnung kommt, entscheidet die Fassung: hat sie eine Kategoriedatei (Wikis, WIKI-75), ordnet `wiki.py` sie
über deren Kategorien in einem Schritt ein (Stufe 2); sonst bringt ihr eigener Index Etiketten mit (Stufe 1)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, get_args

from pydantic import BaseModel, Field

from appkern.app.begleiter import Begleiter
from appkern.auftraege import Art as Auftragsart, AuftragFehler, Auftraege, Kontext

from ..bibliothek import Bibliothek, BuchFehlt
from ..eigenindex.ablage import Eigenindizes
from ..modell.buch import Art, Buch
from . import etiketten, wiki
from .ablage import Katalogablage
from .ordnen import OHNE, Einordner, fingerabdruck, grundgeruest_einspielen
from .zaehlen import zaehlen

logger = logging.getLogger("nachschlag.katalog")

ART = "katalog"
TAKT_S = 600.0
#: so viele Seiten je Stück; danach steht der Stand in der Ablage
STUECK = 2000


class KatalogEingabe(BaseModel):
    buch: str = Field(min_length=1, description="Kennung der Fassung")


def zahl(n: int) -> str:
    return f"{n:,}".replace(",", ".")


@dataclass(frozen=True)
class Quelle:
    """Woher eine Fassung ihre Ordnung bekommt: Kategoriedatei (`wiki`) oder eigener Index (`eigen`)."""
    weise: Literal["wiki", "eigen"]
    datei: Path

    @property
    def stand(self) -> str:
        """Zeitstempel der Datei: ein neu gebauter Index oder eine neue Kategoriedatei ordnet die Fassung neu."""
        try:
            return str(self.datei.stat().st_mtime_ns)
        except OSError:
            return ""

    def fingerabdruck(self, art: Art) -> str:
        return f"{fingerabdruck(art)}:w{wiki.REGELN}" if self.weise == "wiki" else fingerabdruck(art)


def gilt(b: Buch) -> bool:
    """Gehört die Fassung in den Katalog? Nicht ins Archiv ersetzt (oder ausdrücklich mitgenutzt) und kein Thema, das
    sein Bündel schon enthält (sonst stünden seine Seiten doppelt da)."""
    return (b.archiv is None or b.archiv.mitnutzen) and not b.buendel_im_gesamt


class Katalogjob(Begleiter):
    def __init__(self, auftraege: Auftraege, ablage: Katalogablage, eigen: Eigenindizes, kategorien: Eigenindizes,
                 bibliothek: Bibliothek, an: Callable[[], bool], *, takt_s: float = TAKT_S,
                 schlafen: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        self._auftraege, self._ablage, self._eigen, self._kategorien = auftraege, ablage, eigen, kategorien
        self._bibliothek = bibliothek
        self._an, self._takt, self._schlafen = an, takt_s, schlafen
        self._aufgabe: asyncio.Task | None = None
        auftraege.anmelden(Auftragsart(name=ART, titel="Kategorien ordnen", arbeit=self._arbeit, eingabe=KatalogEingabe,
                                       gegenstand=lambda e: e["buch"], hoechstens=1, nach_neustart="fortsetzen",
                                       fortsetzbar=True))

    async def starten(self) -> None:
        self._aufgabe = asyncio.create_task(self._wachen())

    async def stoppen(self) -> None:
        if self._aufgabe:
            self._aufgabe.cancel()

    async def _wachen(self) -> None:
        while True:
            try:
                await self.pruefen()
            except Exception:  # noqa: BLE001 - beim nächsten Takt wieder
                logger.exception("Katalog: fällige Fassungen")
            await self._schlafen(self._takt)

    def quelle(self, kennung: str) -> Quelle | None:
        if pfad := self._kategorien.datei(kennung):
            return Quelle("wiki", pfad)
        if pfad := self._eigen.datei(kennung):
            return Quelle("eigen", pfad)
        return None

    def _indexstand(self, kennung: str) -> str:
        q = self.quelle(kennung)
        return q.stand if q else ""

    def _faellig(self, b: Buch) -> bool:
        q = self.quelle(b.kennung)
        if q is None or not q.stand:
            return False
        with self._ablage.lesen(b.art) as v:
            if v is None:
                return True
            z = v.execute("SELECT index_stand, geruest, fertig FROM stand WHERE buch=?", (b.kennung,)).fetchone()
            return z is None or z[0] != q.stand or z[1] != q.fingerabdruck(b.art) or not z[2]

    def aufraeumen(self, geltende: set[str]) -> list[str]:
        """Fassungen aus dem Katalog nehmen, die die Bibliothek nicht mehr kennt oder die nicht mehr gelten."""
        weg: list[str] = []
        for art in get_args(Art):
            with self._ablage.lesen(art) as v:
                alte = [] if v is None else [z[0] for z in v.execute("SELECT buch FROM stand")]
            raus = [b for b in alte if b not in geltende]
            for b in raus:
                self._ablage.fassung_entfernen(art, b)
            weg += raus
        return weg

    async def pruefen(self) -> list[str]:
        """Fällige Fassungen einreihen; nicht mehr geltende aus dem Katalog nehmen. Gibt die eingereihten zurück."""
        if not self._an():
            return []
        stand = await self._bibliothek.stand()
        if not stand.fehler:          # ließ sich eine Datei nicht öffnen, bleibt alles, wie es ist (lieber nichts verlieren)
            geltende = {b.kennung for b in stand.buecher if gilt(b)}
            if weg := await asyncio.to_thread(self.aufraeumen, geltende):
                logger.info("Katalog: %s nicht mehr dabei", ", ".join(weg))
        eingereiht = []
        for b in stand.buecher:
            try:
                faellig = gilt(b) and await asyncio.to_thread(self._faellig, b)
            except Exception:  # noqa: BLE001 - ein Buch hält die Runde nicht an, die anderen kommen trotzdem dran
                logger.exception("Katalog: ob %s fällig ist", b.kennung)
                continue
            if faellig:
                await self._auftraege.einreihen(ART, KatalogEingabe(buch=b.kennung), titel=f"Kategorien ordnen: {b.titel}",
                                                von="Katalog")
                eingereiht.append(b.kennung)
        return eingereiht

    def _vorbereiten(self, b: Buch, indexstand: str) -> tuple[int, int]:
        """Grundgerüst einspielen; passt der Stand der Fassung nicht mehr (neuer Index, neues Grundgerüst), beginnt sie
        von vorn. Gibt die Nummer der letzten eingeordneten Seite und die Zahl der eingeordneten zurück."""
        geruest = fingerabdruck(b.art)
        with self._ablage.datei(b.art) as v:
            if nr := v.execute("SELECT nr FROM wikibuch WHERE buch=?", (b.kennung,)).fetchone():
                for tabelle in ("wikiseite", "wikizahl"):    # war die Fassung früher über eine Kategoriedatei eingeordnet
                    v.execute(f"DELETE FROM {tabelle} WHERE buch=?", (nr[0],))  # noqa: S608 - feste Namen
            grundgeruest_einspielen(v, b.art)
            z = v.execute("SELECT index_stand, geruest, ab, seiten FROM stand WHERE buch=?", (b.kennung,)).fetchone()
            if z is not None and z[0] == indexstand and z[1] == geruest:
                v.commit()
                return int(z[2]), int(z[3])
            for tabelle in ("seite", "zuordnung"):
                v.execute(f"DELETE FROM {tabelle} WHERE buch=?", (b.kennung,))  # noqa: S608 - feste Namen
            v.execute("""INSERT OR REPLACE INTO stand (buch, buchname, index_stand, geruest, ab, fertig, seiten)
                         VALUES (?,?,?,?,0,0,0)""", (b.kennung, b.name, indexstand, geruest))
            v.commit()
            return 0, 0

    def _stueck(self, b: Buch, ab: int) -> tuple[int, int] | None:
        """Ein Stück einordnen; None, wenn keine Seiten mehr kommen. Gibt die neue Nummer und die Zahl der Seiten zurück."""
        pfad = self._eigen.datei(b.kennung)
        if pfad is None:
            raise AuftragFehler("Der eigene Index des Buchs ist nicht mehr da")
        seiten = etiketten.seiten(pfad, b.art, ab, STUECK)
        if not seiten:
            return None
        with self._ablage.datei(b.art) as v:
            Einordner(v, b.name).einordnen(b.kennung, seiten)
            v.execute("UPDATE stand SET ab=?, seiten=seiten+? WHERE buch=?", (seiten[-1].nr, len(seiten), b.kennung))
            v.commit()
        return seiten[-1].nr, len(seiten)

    def _abschliessen(self, b: Buch) -> int:
        with self._ablage.datei(b.art) as v:
            v.execute("UPDATE stand SET fertig=1 WHERE buch=?", (b.kennung,))
            v.execute("INSERT OR REPLACE INTO angaben (schluessel, wert) VALUES ('zuletzt', ?)",
                      (datetime.now(UTC).isoformat(timespec="seconds"),))
            zaehlen(v)
            ohne = v.execute("SELECT count(*) FROM zuordnung WHERE buch=? AND kategorie=?", (b.kennung, OHNE)).fetchone()[0]
            v.commit()
            return int(ohne)

    def _wiki(self, b: Buch, q: Quelle, melden: Callable[[int, int], None]) -> wiki.Ergebnis:
        """Eine Fassung eines Wikis in einem Schritt einordnen; geschrieben wird erst am Ende (abgebrochen: nichts)."""
        with self._ablage.datei(b.art) as v:
            grundgeruest_einspielen(v, b.art)
            for tabelle in ("seite", "zuordnung"):          # war die Fassung früher über einen eigenen Index eingeordnet
                v.execute(f"DELETE FROM {tabelle} WHERE buch=?", (b.kennung,))  # noqa: S608 - feste Namen
            e = wiki.Wikieinordnung(v, b.kennung, b.name).einordnen(q.datei, wiki.synonyme(v), melden)
            v.execute("""INSERT OR REPLACE INTO stand (buch, buchname, index_stand, geruest, ab, fertig, seiten)
                         VALUES (?,?,?,?,0,1,?)""", (b.kennung, b.name, q.stand, q.fingerabdruck(b.art), e.seiten))
            v.execute("INSERT OR REPLACE INTO angaben (schluessel, wert) VALUES ('zuletzt', ?)",
                      (datetime.now(UTC).isoformat(timespec="seconds"),))
            zaehlen(v)
            v.commit()
            return e

    async def _wiki_arbeit(self, k: Kontext, b: Buch, q: Quelle) -> dict:
        schleife = asyncio.get_running_loop()

        def melden(erledigt: int, gesamt: int) -> None:
            # aus dem Faden der Einordnung: wirft, wenn der Auftrag abgebrochen wurde (dann bleibt der alte Stand)
            asyncio.run_coroutine_threadsafe(k.pruefen(), schleife).result()
            text = f"{zahl(erledigt)} von {zahl(gesamt)} Seiten eingeordnet"
            asyncio.run_coroutine_threadsafe(k.fortschritt(erledigt / gesamt if gesamt else None, text), schleife).result()

        e = await asyncio.to_thread(self._wiki, b, q, melden)
        return {"seiten": e.seiten, "ohne_einordnung": e.ohne}

    async def _arbeit(self, k: Kontext) -> dict:
        try:
            b = await self._bibliothek.buch(k.eingabe.buch)
        except BuchFehlt as f:
            raise AuftragFehler("Das Buch ist nicht mehr in der Bibliothek") from f
        q = self.quelle(b.kennung)
        if q is None:
            raise AuftragFehler("Das Buch hat weder Kategoriedatei noch eigenen Index; so bringt es keine Ordnung mit")
        if q.weise == "wiki":
            return await self._wiki_arbeit(k, b, q)
        pfad = q.datei
        gesamt = await asyncio.to_thread(etiketten.anzahl, pfad)
        ab, erledigt = await asyncio.to_thread(self._vorbereiten, b, self._indexstand(b.kennung))
        while True:
            await k.pruefen()
            await k.fortschritt(erledigt / gesamt if gesamt else None, f"{zahl(erledigt)} von {zahl(gesamt)} Seiten eingeordnet")
            weiter = await asyncio.to_thread(self._stueck, b, ab)
            if weiter is None:
                break
            ab, n = weiter
            erledigt += n
        ohne = await asyncio.to_thread(self._abschliessen, b)
        return {"seiten": erledigt, "ohne_einordnung": ohne}
