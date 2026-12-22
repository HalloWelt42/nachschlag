"""Die Einbettung der Bücher im Fundus, aus Nachschlag bedient (HELF-542, Stufe 6): je Buch der Zustand, der Stand der
Fassungen, wo es liegt und sein Platz in der Reihe; dazu Einschalten, Ruhen, Ausschalten und Umsortieren.

Die Wahrheit hält der Fundus (`/api/v1/zimbuecher`, `/api/v1/einbettung/reihenfolge`); Nachschlag liest mit seinem
App-Schlüssel und schaltet im Auftrag der angemeldeten Person (deren Sitzung geht mit). Der Fundus nennt ein Buch beim
Dateinamen ohne Datum (`klexikon_de_all_maxi`), so wie Nachschlag seinen Stamm. Was Eingebettetes entfernt, geht nur mit
dem Zeichen aus einer Vorschau der Folgen; das Zeichen löst erst ein zweiter Schritt der Person ein.

Die Reihe der Bücher ist die Reihenfolge der Einbettung, beschränkt auf die ZIM-Bücher. Umsortiert werden nur deren
Plätze untereinander: die übrigen Quellen des Fundus (Web-Dokus, Ordner, eigene Texte) behalten ihre Plätze."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from datetime import datetime
from typing import Literal

import httpx
from pydantic import BaseModel, Field

from appkern.verbund import ARBEIT, Verbund, VerbundFehler

Zustand = Literal["an", "ruht", "aus"]
Lauf = Literal["rechnet", "wartet", "zurueckgestellt", "fertig", "angehalten", ""]
Wohin = Literal["vorn", "vor", "zurueck", "ende"]


class Einbettungsfassung(BaseModel):
    fassung: str                                # Dateiname mit Datum, wie die Kennung in Nachschlag
    zustand: Literal["laeuft", "fertig", "abgeloest", "gestoppt"]
    artikel: int | None = None
    zugefuehrt: int | None = None
    abschnitte: int | None = None
    eingebettet: int | None = None
    anteil: float | None = None
    restdauer_s: float | None = None
    fertig: datetime | None = None


class Einbettungsort(BaseModel):
    sammlung: str = ""                          # Name der Sammlung im Fundus
    collection: str = ""
    speicher: Literal["gross", "klein"] = "gross"
    modell: str = ""
    dimension: int | None = None


class Bucheinbettung(BaseModel):
    buch: str                                   # Stamm: Dateiname ohne Datum
    titel: str
    zustand: Zustand
    grund: str = ""
    fassungen: list[Einbettungsfassung] = Field(default_factory=list)
    ort: Einbettungsort | None = None
    groesse_bytes: int | None = None
    form: str = ""
    platz: int | None = None                    # in der Reihe der Bücher, ab 1; ohne: nicht in der Reihe
    lauf: Lauf = ""                             # was die Reihe mit dem Buch gerade tut
    verschiebbar: bool = False                  # der Fundus nennt die Quelle jedes Buchs der Reihe (ab Fundus 0.43)
    anteil: float | None = None                 # eingebettet, über alle Fassungen der Reihe
    ende: datetime | None = None                # voraussichtlich fertig


class Einbettungsstand(BaseModel):
    eingestellt: bool = True                    # ohne Fundus-Adresse: keine Bedeutungssuche, nichts zu zeigen
    erreichbar: bool                            # ohne Fundus: keine Labels, nichts zu schalten
    meldung: str = ""
    buecher: list[Bucheinbettung] = Field(default_factory=list)   # in der Reihe zuerst, nach Platz, dann die übrigen


class Vorschauwunsch(BaseModel):
    zustand: Zustand | None = None
    uebernehmen: str = ""                       # Fassung, die die Reißleine gestoppt hat


class Vorschau(BaseModel):
    """Die Folgen, bevor etwas geschieht, wie der Fundus sie nennt."""
    buch: str
    titel: str
    bisher: Zustand
    zustand: Zustand | None = None
    uebernehmen: str = ""
    moeglich: bool = True
    grund: str = ""
    folgen: list[str] = Field(default_factory=list)
    sammlung: str = ""
    collection: str = ""
    artikel: int | None = None
    abschnitte: int | None = None
    geschaetzt: bool = False
    groesse_bytes: int | None = None
    rechenzeit_s: float | None = None
    frei_gb: float | None = None
    reserve_gb: float = 0.0
    bestaetigung: str = ""                      # leer: keine Bestätigung nötig
    gilt_bis: datetime | None = None


class Schalten(BaseModel):
    zustand: Zustand
    bestaetigung: str = ""                      # nur für aus


class Bestaetigung(BaseModel):
    bestaetigung: str


class Verschieben(BaseModel):
    wohin: Wohin


class Einbettungsfehler(Exception):
    """Der Fundus lehnt ab oder antwortet nicht; `status` wie seine Antwort (503 ohne Antwort)."""

    def __init__(self, meldung: str, status: int) -> None:
        super().__init__(meldung)
        self.meldung, self.status = meldung, status


ZIMBUECHER = "/api/v1/zimbuecher"
REIHENFOLGE = "/api/v1/einbettung/reihenfolge"
KLEIN = "vektorspeicher-klein"                  # Endung des kleinen Vektorspeichers in der Leitstelle
#: Lesen beim Fundus: die Bücherliste zählt dort, gemessen 2 bis 4 s, kalt über 10 s (22.12.2026); großzügig bemessen
LESEN = httpx.Timeout(30.0, connect=10.0)
GILT_S = 30.0                                   # so lange gilt ein Stand für alle Anfragen (Liste, Angaben, Labels)
HALTEN_S = 600.0                                # so lange bleibt der letzte gute Stand, wenn der Fundus kurz nicht antwortet


class Einbettung:
    def __init__(self, verbund: Callable[[], Verbund], adresse: Callable[[], str],
                 geaendert: Callable[[], None] = lambda: None) -> None:
        """`geaendert()`: nach jedem Schalten, damit die Bedeutungssuche ihre Bücher gleich neu abgleicht."""
        self._verbund, self._adresse, self._geaendert = verbund, adresse, geaendert
        self._letzter: tuple[float, str, datetime, Einbettungsstand] | None = None   # Zeit, Adresse, Uhrzeit, Stand
        self._sperre = asyncio.Lock()           # gleichzeitige Anfragen teilen sich einen Abruf

    # --- Lesen --------------------------------------------------------------------------------------------------------

    async def stand(self, neu: bool = False) -> Einbettungsstand:
        """Der Stand aller Bücher; `neu` nach dem Schalten. Ein Stand gilt GILT_S; antwortet der Fundus nicht, bleibt der
        letzte gute bis HALTEN_S stehen, mit dem Grund in `meldung`."""
        adresse = self._adresse().strip()
        if not adresse:
            return Einbettungsstand(eingestellt=False, erreichbar=False, meldung="Kein Fundus eingestellt")
        async with self._sperre:
            letzter = self._letzter if self._letzter and self._letzter[1] == adresse else None
            if letzter and not neu and time.monotonic() - letzter[0] < GILT_S:
                return letzter[3]
            try:
                buecher, plaetze = await asyncio.gather(self._get(ZIMBUECHER), self._get(REIHENFOLGE))
            except Einbettungsfehler as f:
                if letzter and time.monotonic() - letzter[0] < HALTEN_S:
                    return letzter[3].model_copy(update={
                        "meldung": f"Stand von {letzter[2]:%H:%M} Uhr, der Fundus antwortet gerade nicht ({f.meldung})"})
                return Einbettungsstand(erreichbar=False, meldung=f.meldung)
            s = Einbettungsstand(erreichbar=True, buecher=zusammenfassen(buecher.get("buecher", []), plaetze.get("plaetze", [])))
            self._letzter = (time.monotonic(), adresse, datetime.now().astimezone(), s)
            return s

    # --- Schalten, im Auftrag der Person -----------------------------------------------------------------------------

    async def vorschau(self, buch: str, w: Vorschauwunsch, sitzung: str) -> Vorschau:
        return Vorschau.model_validate(await self._anfrage("POST", f"{ZIMBUECHER}/{buch}/vorschau", sitzung,
                                                           w.model_dump(exclude_defaults=True)))

    async def schalten(self, buch: str, s: Schalten, sitzung: str) -> None:
        await self._anfrage("PUT", f"{ZIMBUECHER}/{buch}", sitzung, s.model_dump())
        self._geaendert()

    async def uebernehmen(self, buch: str, fassung: str, b: Bestaetigung, sitzung: str) -> None:
        await self._anfrage("POST", f"{ZIMBUECHER}/{buch}/fassungen/{fassung}/uebernehmen", sitzung, b.model_dump())
        self._geaendert()

    async def verschieben(self, buch: str, wohin: Wohin, sitzung: str) -> None:
        """Das Buch innerhalb der Reihe der Bücher verschieben; die anderen Quellen bleiben, wo sie sind."""
        buecher, plaetze = (await self._get(ZIMBUECHER)).get("buecher", []), (await self._get(REIHENFOLGE)).get("plaetze", [])
        neu = umsortieren(buecher, plaetze, buch, wohin)
        if neu is not None:
            await self._anfrage("PUT", REIHENFOLGE, sitzung, {"kennungen": neu})

    # --- Verbund -------------------------------------------------------------------------------------------------------

    async def _get(self, pfad: str) -> dict:
        return await self._anfrage("GET", pfad, None, None, LESEN)

    async def _anfrage(self, methode: str, pfad: str, sitzung: str | None, json: dict | None, timeout=ARBEIT) -> dict:
        if not self._adresse().strip():
            raise Einbettungsfehler("Kein Fundus eingestellt", 503)
        art = {"json": json} if json is not None else {}
        try:
            antwort = await self._verbund().anfrage(methode, self._adresse(), pfad, sitzung=sitzung,
                                                       timeout=timeout, **art)
            return antwort.json()
        except VerbundFehler as f:
            raise Einbettungsfehler(f.meldung, f.status or 503) from f
        except ValueError as f:
            raise Einbettungsfehler("Der Fundus antwortet unverständlich", 502) from f


# --- Regeln, ohne Verbund (getestet für sich) -------------------------------------------------------------------------

def quellen(buecher: list[dict], plaetze: list[dict], *, nur_genannte: bool = False) -> dict[str, str]:
    """Kennung der Quelle im Fundus je Buch: aus `quelle`, sonst über den Rang (= Platz in der Reihenfolge desselben
    Stands). Der Rang reicht zum Anzeigen; umsortiert wird nur mit `quelle` (`nur_genannte`), so will es der Fundus."""
    am_platz = {} if nur_genannte else {p.get("platz"): p.get("kennung", "") for p in plaetze}
    return {b["buch"]: q for b in buecher if (q := b.get("quelle") or am_platz.get(b.get("rang")) or "")}


def verschiebbar(buecher: list[dict], plaetze: list[dict]) -> bool:
    """Jedes Buch der Reihe trägt seine Quelle: erst dann lassen sich die Plätze der Bücher sicher tauschen."""
    return quellen(buecher, plaetze) == quellen(buecher, plaetze, nur_genannte=True)


def zusammenfassen(buecher: list[dict], plaetze: list[dict]) -> list[Bucheinbettung]:
    je_quelle = {p.get("kennung"): p for p in plaetze}
    zu_quelle = quellen(buecher, plaetze)
    in_reihe = sorted((b for b in buecher if zu_quelle.get(b["buch"]) in je_quelle),
                      key=lambda b: je_quelle[zu_quelle[b["buch"]]].get("platz", 0))
    platz_von = {b["buch"]: i for i, b in enumerate(in_reihe, start=1)}
    schieben = verschiebbar(buecher, plaetze)
    ergebnis = []
    for b in in_reihe + [b for b in buecher if b["buch"] not in platz_von]:
        p = je_quelle.get(zu_quelle.get(b["buch"], ""), {})
        ort = b.get("ort")
        ergebnis.append(Bucheinbettung(
            buch=b["buch"], titel=b.get("titel") or b["buch"], zustand=b.get("zustand", "aus"), grund=b.get("grund", ""),
            fassungen=[Einbettungsfassung.model_validate(f) for f in b.get("fassungen", [])],
            ort=Einbettungsort(sammlung=ort.get("sammlung_name", ""), collection=ort.get("collection", ""),
                               speicher="klein" if (ort.get("vektorspeicher") or "").rstrip("/").endswith(KLEIN) else "gross",
                               modell=ort.get("modell", ""), dimension=ort.get("dimension")) if ort else None,
            groesse_bytes=b.get("groesse_bytes"), form=b.get("form", ""), platz=platz_von.get(b["buch"]),
            lauf=p.get("zustand", ""), anteil=p.get("anteil"), ende=b.get("ende") or p.get("ende"),
            verschiebbar=schieben and b["buch"] in platz_von))
    return ergebnis


def umsortieren(buecher: list[dict], plaetze: list[dict], buch: str, wohin: Wohin) -> list[str] | None:
    """Die ganze Reihenfolge nach dem Verschieben, oder None, wenn sich nichts ändert. Die ZIM-Bücher tauschen nur ihre
    Plätze untereinander; jede andere Quelle bleibt auf ihrem."""
    if not verschiebbar(buecher, plaetze):
        raise Einbettungsfehler("Der Fundus nennt die Quellen der Bücher noch nicht; umsortieren geht ab Fundus 0.43", 409)
    alle = [p["kennung"] for p in sorted(plaetze, key=lambda p: p.get("platz", 0))]
    zim = set(quellen(buecher, plaetze, nur_genannte=True).values())
    reihe = [k for k in alle if k in zim]
    eigene = quellen(buecher, plaetze, nur_genannte=True).get(buch)
    if eigene not in reihe:
        raise Einbettungsfehler("Das Buch steht nicht in der Reihe; erst einschalten", 409)
    i = reihe.index(eigene)
    ziel = {"vorn": 0, "vor": max(i - 1, 0), "zurueck": min(i + 1, len(reihe) - 1), "ende": len(reihe) - 1}[wohin]
    if ziel == i:
        return None
    reihe.insert(ziel, reihe.pop(i))
    folge = iter(reihe)
    return [next(folge) if k in zim else k for k in alle]
