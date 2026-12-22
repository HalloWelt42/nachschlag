"""Bedeutungssuche als Anbindung (Port): Nachschlag rechnet keine Einbettungen selbst. Heute angebunden: Fundus, der die
Artikel jedes Buchs nach Abschnitten eingebettet hält (HELF-542: je Buch eine Sammlung). Ohne Anbindung oder wenn sie
nicht rechtzeitig antwortet, sucht Nachschlag nur im Index."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import unquote

from appkern.verbund import Verbund, VerbundFehler

from .anbindung import Buchort


class BedeutungFehlt(Exception):
    """Keine Bedeutungssuche: nicht angebunden, nicht erreichbar oder Fehler; `meldung` in Worten."""

    def __init__(self, meldung: str) -> None:
        super().__init__(meldung)
        self.meldung = meldung


@dataclass(frozen=True)
class Fundstelle:
    buch: str            # Kennung des Buchs in Nachschlag
    pfad: str            # Pfad im Buch
    titel: str
    abschnitt: str
    text: str
    passung: float       # 0 bis 1, größer passt besser


class Bedeutung(Protocol):
    def buecher(self) -> list[str]:
        """Kennungen der Bücher, in denen sie suchen kann; leer: nicht angebunden."""
        ...

    async def suchen(self, frage: str, anzahl: int, buecher: Sequence[str]) -> list[Fundstelle]:
        """Die besten Stellen in diesen Büchern (eine Auswahl aus `buecher()`), gemeinsam geordnet."""
        ...


def _passung(treffer: dict) -> float:
    """Wie gut ein Treffer passt: der Wert der Nachbewertung, ohne sie die Nähe der Bedeutung, sonst die Rangfusion."""
    for schluessel in ("passung", "dicht", "rrf"):
        if (wert := treffer.get(schluessel)) is not None:
            return float(wert)
    return 0.0


class FundusBedeutung:
    """Fundus: POST /api/v1/suche über die Sammlungen der gewählten Bücher in einer Anfrage, hybrid (Bedeutung und
    Wörter) und auf Wunsch nachbewertet (HELF-542: ein Reranker ordnet die Kandidaten neu, gemessen Recall@5 0,66 statt
    0,55, rund 2,9 statt 0,8 s). Treffer tragen ihre Herkunft als `<vorsilbe><Pfad im Buch>`; die Vorsilbe sagt, aus
    welchem Buch sie kommen. Ist der Nachbewerter kalt oder fällt er aus, kommen die Treffer in hybrider Folge ohne
    `passung`."""

    def __init__(self, verbund: Callable[[], Verbund], adresse: Callable[[], str], orte: Callable[[], list[Buchort]],
                 nachbewerten: Callable[[], bool] = lambda: True) -> None:
        self._verbund, self._adresse, self._orte = verbund, adresse, orte
        self._nachbewerten = nachbewerten

    def buecher(self) -> list[str]:
        return [o.kennung for o in self._orte()] if self._adresse().strip() else []

    async def suchen(self, frage: str, anzahl: int, buecher: Sequence[str]) -> list[Fundstelle]:
        gewaehlt = set(buecher)
        orte = [o for o in self._orte() if o.kennung in gewaehlt] if self._adresse().strip() else []
        if not orte:
            raise BedeutungFehlt("keine Bedeutungssuche für diese Bücher angebunden")
        try:
            antwort = await self._verbund().anfrage("POST", self._adresse(), "/api/v1/suche", json={
                "frage": frage, "sammlungen": list(dict.fromkeys(o.sammlung for o in orte)), "anzahl": anzahl,
                "art": "beides", "hybrid": True, "nachbewerten": self._nachbewerten()})
        except VerbundFehler as f:
            raise BedeutungFehlt(f"Bedeutungssuche antwortet nicht: {f.meldung}") from f
        daten = antwort.json()
        if daten.get("nur_woertlich") or daten.get("volltext"):
            raise BedeutungFehlt("Bedeutungssuche gerade nur wörtlich (Einbettung nicht erreichbar)")
        genau = sorted(orte, key=lambda o: len(o.vorsilbe), reverse=True)     # die genaueste Vorsilbe zuerst
        stellen: list[Fundstelle] = []
        for t in daten.get("treffer", []):
            herkunft = t.get("herkunft", "")
            ort = next((o for o in genau if herkunft.startswith(o.vorsilbe)), None)
            if ort is None:                                       # fremde Herkunft: kein Buch, das sie öffnen könnte
                continue
            teile = (t.get("titel") or "").split(" > ")
            stellen.append(Fundstelle(buch=ort.kennung, pfad=unquote(herkunft[len(ort.vorsilbe):]),
                                      titel=teile[1] if len(teile) > 1 else teile[0],
                                      abschnitt=t.get("ueberschrift") or "", text=t.get("text") or "",
                                      passung=_passung(t)))
        return stellen
