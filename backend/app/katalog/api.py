"""Wege der Seite Kategorien (HELF-541): Stand je Art, Baum der Oberkategorien, eine Kategorie mit Artikeln, Entscheiden."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import get_args

from fastapi import APIRouter, HTTPException, Query

from appkern.app import Geruest
from appkern.auftraege import Auftraege

from ..bibliothek import Bibliothek, BuchFehlt
from ..modell.buch import Art
from . import abfrage, wiki
from .ablage import Katalogablage
from .job import ART
from .modelle import Entscheidung, Kategorieansicht, Katalogbaum, Katalogstand
from .ordnen import entscheiden
from .zaehlen import zaehlen


def router(geruest: Geruest, ablage: Katalogablage, bibliothek: Bibliothek, auftraege: Auftraege,
           an: Callable[[], bool], schwelle: Callable[[], float], kategoriedatei: abfrage.Kategoriedatei) -> APIRouter:
    r = APIRouter(prefix="/api/v1/katalog", tags=["katalog"], dependencies=[geruest.pflicht])

    @r.get("", response_model=Katalogstand, summary="Stand des Katalogs je Art")
    async def stand() -> Katalogstand:
        s = schwelle()
        arten = [a for art in get_args(Art) if (a := await asyncio.to_thread(abfrage.art_stand, ablage, art, s))]
        laeuft = (await auftraege.liste(zustand=("laeuft", "wartet"), art=ART, grenze=1)).gesamt > 0
        return Katalogstand(arten=arten, laeuft=laeuft, an=an(), schwelle=s)

    @r.get("/{art}", response_model=Katalogbaum, summary="Oberkategorien einer Art mit ihren größten Unterkategorien")
    async def baum(art: Art) -> Katalogbaum:
        return await asyncio.to_thread(abfrage.baum, ablage, art)

    @r.get("/{art}/kategorie", response_model=Kategorieansicht, summary="Eine Kategorie mit Unterkategorien und Artikeln")
    async def kategorie(art: Art, kennung: str = Query(min_length=1, max_length=2000, description="Kennung der Kategorie; "
                                                       "`vorschlaege`: alle unsicheren Zuordnungen, `ohne`: ohne Einordnung"),
                        buch: str = Query("", max_length=400, description="nur Artikel dieser Fassung"),
                        nach: str = Query("", max_length=4000, description="Marke `weiter` des vorigen Abschnitts; "
                                                                           "leer: der erste"),
                        anzahl: int = Query(50, ge=1, le=200)) -> Kategorieansicht:
        try:
            return await asyncio.to_thread(abfrage.kategorie, ablage, art, kennung, schwelle(), kategoriedatei,
                                           buch, nach, anzahl)
        except abfrage.KeineKategorie as f:
            raise HTTPException(404, "Keine solche Kategorie") from f
        except abfrage.FalscheMarke as f:
            raise HTTPException(400, "Die Marke für den nächsten Abschnitt ist ungültig") from f

    @r.post("/{art}/entscheidung", status_code=204, dependencies=[geruest.mensch],
            summary="Eine Zuordnung bestätigen oder verwerfen")
    async def entscheidung(art: Art, e: Entscheidung) -> None:
        """Gilt für das Buch über alle Fassungen, auch künftige; verworfen fällt die Seite aus der Kategorie."""
        try:
            buchname = (await bibliothek.buch(e.buch)).name
        except BuchFehlt as f:
            raise HTTPException(404, "Das Buch ist nicht in der Bibliothek") from f

        def schreiben() -> None:
            fassungen = abfrage.fassungen(ablage, art, buchname)
            wikis = {f: datei for f in fassungen if abfrage.wikifassung(ablage, art, f) and (datei := kategoriedatei(f))}
            with ablage.datei(art) as v:
                entscheiden(v, buchname, fassungen, e.pfad, e.kategorie, e.urteil)
                for fassung, datei in wikis.items():
                    if (seite := wiki.seitennummer(datei, e.pfad)) is not None:
                        wiki.entscheiden(v, fassung, seite, e.kategorie, e.urteil)
                if e.urteil == "nein":
                    zaehlen(v)
                v.commit()
        await asyncio.to_thread(schreiben)

    return r
