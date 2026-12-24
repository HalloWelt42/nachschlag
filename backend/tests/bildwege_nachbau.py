"""Bildadressen für Proben ohne Bücher: jedes gespeicherte Bild gilt als vorhanden."""

from app.medienweg import Bildwege


def ohne_buch() -> Bildwege:
    async def kein_leitbild(_kennung: str, _pfad: str) -> str:
        return ""
    return Bildwege(lambda _kennung, _pfad: True, kein_leitbild)
