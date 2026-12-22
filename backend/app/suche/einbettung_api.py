"""Wege der Einbettung (HELF-542, Stufe 6): Stand aller Bücher für Labels und Angaben der Bibliothek, dazu Vorschau,
Schalten, Übernehmen und Umsortieren. Gelesen wird mit dem Schlüssel der App, geschaltet nur von einer Person in der
Oberfläche und in ihrem Auftrag beim Fundus."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from appkern.app import Geruest
from appkern.sitzungskopf import KOPF

from .einbettung import (Bestaetigung, Einbettung, Einbettungsfehler, Einbettungsstand, Schalten, Verschieben, Vorschau,
                         Vorschauwunsch)


def _sitzung(request: Request) -> str:
    sitzung = request.headers.get(KOPF, "")
    if not sitzung:
        raise HTTPException(401, "Schalten geht nur angemeldet in der Oberfläche")
    return sitzung


def router(geruest: Geruest, einbettung: Einbettung) -> APIRouter:
    r = APIRouter(prefix="/api/v1/einbettung", tags=["einbettung"])

    async def weiter(aufruf):
        try:
            return await aufruf
        except Einbettungsfehler as f:
            raise HTTPException(f.status, f.meldung) from f

    @r.get("", response_model=Einbettungsstand, dependencies=[geruest.pflicht],
           summary="Einbettung aller Bücher im Fundus: Zustand, Fassungen, Ort, Platz in der Reihe")
    async def stand() -> Einbettungsstand:
        """Antwortet der Fundus nicht, `erreichbar` false mit dem Grund (dann keine Labels, nichts zu schalten); bis zehn
        Minuten lang gilt dann der letzte gute Stand, mit dem Grund in `meldung`."""
        return await einbettung.stand()

    @r.post("/{buch}/vorschau", response_model=Vorschau, dependencies=[geruest.mensch],
            summary="Folgen eines neuen Zustands oder einer Übernahme; ändert nichts")
    async def vorschau(buch: str, w: Vorschauwunsch, request: Request) -> Vorschau:
        """`buch`: Dateiname ohne Datum. Entfernt der Wechsel Eingebettetes, steht in `bestaetigung` das Zeichen dafür."""
        return await weiter(einbettung.vorschau(buch, w, _sitzung(request)))

    @r.put("/{buch}", response_model=Einbettungsstand, dependencies=[geruest.mensch],
           summary="Buch einschalten, ruhen lassen oder ausschalten (aus nur mit dem Zeichen aus der Vorschau)")
    async def schalten(buch: str, s: Schalten, request: Request) -> Einbettungsstand:
        await weiter(einbettung.schalten(buch, s, _sitzung(request)))
        return await einbettung.stand(neu=True)

    @r.post("/{buch}/fassungen/{fassung}/uebernehmen", response_model=Einbettungsstand, dependencies=[geruest.mensch],
            summary="Eine gestoppte Fassung trotzdem übernehmen, mit dem Zeichen aus der Vorschau")
    async def uebernehmen(buch: str, fassung: str, b: Bestaetigung, request: Request) -> Einbettungsstand:
        await weiter(einbettung.uebernehmen(buch, fassung, b, _sitzung(request)))
        return await einbettung.stand(neu=True)

    @r.post("/{buch}/verschieben", response_model=Einbettungsstand, dependencies=[geruest.mensch],
            summary="Das Buch in der Reihe der Bücher verschieben (vorn, vor, zurueck, ende)")
    async def verschieben(buch: str, v: Verschieben, request: Request) -> Einbettungsstand:
        """Nur die Bücher tauschen ihre Plätze; die übrigen Quellen des Fundus bleiben, wo sie sind."""
        await weiter(einbettung.verschieben(buch, v.wohin, _sitzung(request)))
        return await einbettung.stand(neu=True)

    return r
