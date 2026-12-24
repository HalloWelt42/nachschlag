"""Suche über die Bücher der Bibliothek: der Index antwortet immer (der eigene, wenn das Buch einen hat, sonst der
Index der ZIM-Datei); die Bedeutungssuche läuft gleichzeitig mit einer
Wartezeit. Gemischt wird nach Rang (Reciprocal Rank Fusion, k = 60): ein Treffer, den beide Wege finden, steigt.
Antwortet die Bedeutungssuche nicht rechtzeitig oder ist sie nicht angebunden, steht `nur_index` in der Antwort; läuft sie
noch, zusätzlich `bedeutung_ausstehend`: eine Suche mit `nachliefern` wartet länger auf dieselbe Anfrage (nachliefern.py)."""

from __future__ import annotations

import asyncio
import html
import time
from collections.abc import Awaitable, Callable

from ..bibliothek import Bibliothek, BuchFehlt, EintragFehlt
from ..eigenindex import abfrage
from ..eigenindex.ablage import Eigenindizes
from ..modell.buch import Buch
from ..modell.suche import Suchergebnis, Treffer, Vorschlag, Zeiten
from . import index
from .vorschlaege import KANDIDATEN_JE_BUCH, genaue_wege, ordnen
from .bedeutung import Bedeutung, BedeutungFehlt, Fundstelle
from .nachliefern import Ausstehend, LaufendeBedeutung
from .bilder import Trefferbilder

RRF_K = 60
#: Gewichte der beiden Wege je Einstellung Mischung (Index, Bedeutung): der bevorzugte Weg zählt doppelt (WIKI-79)
MISCHUNG: dict[str, tuple[float, float]] = {"index": (2.0, 1.0), "ausgewogen": (1.0, 1.0), "bedeutung": (1.0, 2.0)}


def durchsuchbar(b: Buch, eigen: Eigenindizes) -> bool:
    """Ob die Suche eine Quelle durchsuchen kann: ihre Datei bringt einen Volltextindex mit, oder Nachschlag hat einen
    eigenen gebaut. Die eine Regel für Suche und Bücherliste; ein neuer eigener Index nimmt die Quelle von selbst auf."""
    return b.faehigkeiten.volltext or eigen.datei(b.kennung) is not None


def _rang(platz: int) -> float:
    return 1.0 / (RRF_K + platz)


class Suche:
    def __init__(self, bibliothek: Bibliothek, bedeutung: Bedeutung, wartezeit_s: Callable[[], float],
                 medien: Callable[[str, str], str], eigen: Eigenindizes,
                 nutzbare: Callable[[], Awaitable[list[Buch]]] | None = None, mischung: Callable[[], str] = lambda: "ausgewogen",
                 vorgewaehlt: Callable[[], Awaitable[list[str]]] | None = None,
                 nachliefern_s: Callable[[], float] = lambda: 30.0) -> None:
        """`bedeutung`: sucht in den Büchern, die sie kennt (HELF-542), jeder Treffer nennt sein Buch.
        `nutzbare`: die Quellen ohne Auswahl (ohne archivierte, die nicht mitgenutzt werden, WIKI-46); sonst alle.
        `mischung`: Einstellung, wie die Wege gewichtet werden (MISCHUNG). `vorgewaehlt`: Kennungen der Bücher, in denen
        ohne eigene Auswahl gesucht wird (Einstellung Bücher in der Suche); leer: alle nutzbaren (WIKI-79).
        `nachliefern_s`: so lange wartet eine Nachfrage auf die Bedeutungssuche (WIKI-98)."""
        self._bib, self._bedeutung, self._warten = bibliothek, bedeutung, wartezeit_s
        self._medien, self._eigen = medien, eigen
        self._nutzbare, self._mischung, self._vorgewaehlt = nutzbare, mischung, vorgewaehlt
        self._bilder = Trefferbilder(bibliothek, medien) if medien else None
        self._nachliefern_s = nachliefern_s
        self._laufend = LaufendeBedeutung(bedeutung.suchen)

    async def _buecher(self, auswahl: list[str]) -> list[Buch]:
        """Die gewählten Quellen (auch archivierte, wer sie ausdrücklich wählt), ohne Wahl die aus der Einstellung Bücher
        in der Suche, sonst die nutzbaren."""
        if not auswahl and self._vorgewaehlt is not None:
            auswahl = await self._vorgewaehlt()
        alle = (await self._bib.stand()).buecher if auswahl or self._nutzbare is None else await self._nutzbare()
        return [b for b in alle if durchsuchbar(b, self._eigen) and (not auswahl or b.kennung in auswahl)]

    def _eigen_suchen(self, b: Buch, frage: str, anzahl: int, ab: int) -> tuple[list[Treffer], int] | None:
        """Treffer aus dem eigenen Index des Buchs (Ausschnitte aus dem Index, ohne das Buch zu lesen); None ohne ihn."""
        datei = self._eigen.datei(b.kennung)
        if datei is None:
            return None
        funde, gesamt = abfrage.suchen(datei, frage, anzahl, ab)
        return [Treffer(buch=b.kennung, pfad=f.pfad, titel=f.titel, ausschnitt=f.ausschnitt, wege=["index"], rang=_rang(platz),
                        frage=f.frage) for platz, f in enumerate(funde, ab + 1)], gesamt

    async def _index(self, buecher: list[Buch], frage: str, anzahl: int, ab: int = 0) -> tuple[list[Treffer], int, bool]:
        """Treffer aller gewählten Bücher ab der Stelle `ab`, je Buch nach Platz gerankt (die Indizes verschiedener Bücher
        sind nicht vergleichbar; der Platz schon), ihre Gesamtzahl und ob dahinter noch welche kommen."""
        def suchen(b: Buch) -> tuple[list[Treffer], int, bool]:
            if (eigen := self._eigen_suchen(b, frage, anzahl, ab)) is not None:
                return *eigen, len(eigen[0]) == anzahl
            a = self._bib.archiv(b.kennung)
            pfade, gesamt = index.volltext(a, frage, ab, anzahl)
            treffer, gesehen = [], set()
            for platz, pfad in enumerate(pfade, ab + 1):
                try:
                    # Weiterleitungen und Sprungseiten (Vulpes_vulpes -> Rotfuchs) zeigen auf ihr Ziel; jedes Ziel einmal
                    ziel, _, anker = (self._bib.weiterleitung(b.kennung, pfad) or pfad).partition("#")
                    if ziel in gesehen:
                        continue
                    e = a.get_entry_by_path(ziel)
                    inhalt = bytes(e.get_item().content)
                except (KeyError, RuntimeError):
                    continue
                gesehen.add(ziel)
                treffer.append(Treffer(buch=b.kennung, pfad=ziel, anker=anker, titel=e.title, ausschnitt=index.ausschnitt(inhalt, frage),
                                       wege=["index"], rang=_rang(platz)))
            return treffer, gesamt, len(pfade) == anzahl   # Stellen im Index, nicht die davon gezeigten Seiten

        ergebnisse = await asyncio.gather(*(asyncio.to_thread(suchen, b) for b in buecher))
        return ([t for liste, _, _ in ergebnisse for t in liste], sum(g for _, g, _ in ergebnisse),
                any(mehr for _, _, mehr in ergebnisse))

    async def suchen(self, frage: str, buecher: list[str] | None = None, anzahl: int = 20,
                     wege: str = "beide", nachliefern: bool = False,
                     ab: int | None = None) -> Suchergebnis:
        """`nachliefern`: die Nachfrage, nachdem die Bedeutungssuche nicht rechtzeitig antwortete; sie wartet länger
        (Einstellung) auf dieselbe Anfrage. `ab`: blättern (WIKI-112), ab dieser Stelle des Index, 0 beginnt. Beim
        Blättern fällt nichts unter den Tisch: der Anfang bringt alle Treffer beider Wege (auch mehr als `anzahl`), jede
        weitere Seite die nächsten aus dem Index; `weiter` nennt die Stelle danach."""
        gewaehlt = await self._buecher(buecher or [])
        start = time.perf_counter()
        angebunden = self._bedeutung.buecher()
        im_umfang = {b.kennung for b in gewaehlt}
        bedeutungsbuecher = [k for k in angebunden if k in im_umfang] if wege in ("beide", "bedeutung") and not ab else []
        warten = self._nachliefern_s() if nachliefern else self._warten()
        aufgabe = (asyncio.create_task(self._laufend.suchen(frage, anzahl, bedeutungsbuecher, warten))
                   if bedeutungsbuecher else None)
        try:
            index_treffer, gesamt, mehr = (await self._index(gewaehlt, frage, anzahl, ab or 0) if wege != "bedeutung"
                                           else ([], 0, False))
        except BaseException:
            if aufgabe:
                aufgabe.cancel()
            raise
        index_ms = int((time.perf_counter() - start) * 1000)

        stellen: list[Fundstelle] = []
        hinweis = "" if aufgabe else ("keine Bedeutungssuche angebunden" if not angebunden else "")
        bedeutung_ms: int | None = None
        ausstehend = False
        if aufgabe:
            try:
                stellen, bedeutung_ms = await aufgabe
            except Ausstehend:
                ausstehend = not nachliefern
                hinweis = (f"Bedeutungssuche braucht länger als {warten:.1f} s, ihre Treffer kommen nach" if ausstehend
                           else f"Bedeutungssuche antwortete auch nach {warten:.0f} s nicht")
            except BedeutungFehlt as f:
                hinweis = f.meldung

        w_index, w_bedeutung = MISCHUNG.get(self._mischung(), MISCHUNG["ausgewogen"])
        gemischt: dict[tuple[str, str], Treffer] = {}
        for t in index_treffer:
            t.rang *= w_index
            gemischt[(t.buch, t.pfad)] = t
        beste: Treffer | None = None
        for platz, s in enumerate(stellen, 1):
            schluessel = (s.buch, s.pfad)
            stelle_text = html.escape(s.text[:320]) + (" ..." if len(s.text) > 320 else "")
            if schluessel in gemischt:
                t = gemischt[schluessel]
                t.wege = ["bedeutung", "index"]
                t.rang += w_bedeutung * _rang(platz)
                if not t.abschnitt:
                    t.abschnitt, t.ausschnitt = s.abschnitt, stelle_text
            else:
                gemischt[schluessel] = Treffer(buch=s.buch, pfad=s.pfad, titel=s.titel or s.pfad.replace("_", " "),
                                               abschnitt=s.abschnitt, ausschnitt=stelle_text, wege=["bedeutung"],
                                               rang=w_bedeutung * _rang(platz))
            if beste is None:
                beste = gemischt[schluessel].model_copy()
        liste = sorted(gemischt.values(), key=lambda t: t.rang, reverse=True)
        if ab is None:
            liste = liste[:anzahl]
        if self._bilder is not None:                      # Leitbild je Treffer (WIKI-19), gleichzeitig gelesen
            for t, bild in zip(liste, await asyncio.gather(*(self._bilder.bild(t.buch, t.pfad) for t in liste)), strict=True):
                t.bild = t.bild or bild
        return Suchergebnis(frage=frage, treffer=liste, beste_stelle=beste, nur_index=not stellen, hinweis=hinweis,
                            bedeutung_ausstehend=ausstehend,
                            bedeutung_angebunden=bool(angebunden),
                            zeiten=Zeiten(index_ms=index_ms, bedeutung_ms=bedeutung_ms), index_gesamt=gesamt,
                            weiter=ab + anzahl if ab is not None and mehr else None)

    async def vorschlaege(self, anfang: str, buecher: list[str] | None = None, anzahl: int = 8) -> list[Vorschlag]:
        """Titel zum Getippten aus allen gewählten Büchern, gemeinsam geordnet (vorschlaege.py, WIKI-93): der genaue
        Titel zuerst, Artikel vor Weiterleitungen, jede Seite einmal."""
        gewaehlt = [b for b in await self._buecher(buecher or []) if b.faehigkeiten.titelindex]

        def holen(b: Buch) -> list[Vorschlag]:
            a = self._bib.archiv(b.kennung)
            pfade = list(index.titel(a, anfang, KANDIDATEN_JE_BUCH))
            for w in genaue_wege(anfang):                      # der genaue Titel, auch wenn der Index ihn spät nennt
                for gibt, holt in ((a.has_entry_by_path, a.get_entry_by_path), (a.has_entry_by_title, a.get_entry_by_title)):
                    try:
                        if gibt(w):
                            pfade.insert(0, holt(w).path)
                    except RuntimeError:
                        pass
            ergebnis = []
            for pfad in dict.fromkeys(pfade):
                try:
                    e = a.get_entry_by_path(pfad)
                    weiter = self._bib.weiterleitung(b.kennung, pfad)
                except (KeyError, EintragFehlt, RuntimeError):
                    continue
                ergebnis.append(Vorschlag(buch=b.kennung, pfad=pfad, titel=e.title, weiterleitung=weiter))
            return ergebnis

        listen = await asyncio.gather(*(asyncio.to_thread(holen, b) for b in gewaehlt))
        rang = {b.kennung: i for i, b in enumerate(gewaehlt)}
        return ordnen((v for liste in listen for v in liste), anfang, rang, anzahl)


__all__ = ["Suche", "BuchFehlt", "EintragFehlt"]
