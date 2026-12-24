"""Bildadressen gespeicherter Einträge (Merkzettel, Verlauf, Notizen, Themen) auf die heutige Fassung eines Buchs.

Gespeichert wird die Adresse von damals (/api/v1/inhalt/medien/<Kennung>/<Pfad>); nach dem Umschalten auf eine neue
Fassung gibt es die alte Kennung nicht mehr, und das Bild antwortete 404 (WIKI-97). Beim Lesen zeigt die Adresse darum auf
die Fassung, die heute zum Namen gehört. Hat die neue Fassung dieses Bild nicht mehr (der Artikel zeigt inzwischen ein
anderes, WIKI-123), gilt das heutige Leitbild des Artikels; gibt es keins oder das Buch nicht mehr, bleibt das Bild leer."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from urllib.parse import quote, unquote

MEDIEN = "/api/v1/inhalt/medien/"


class Bildwege:
    def __init__(self, gibt_es: Callable[[str, str], bool], leitbild: Callable[[str, str], Awaitable[str]]) -> None:
        """`gibt_es(kennung, pfad)`: steht ein Medium im Buch (blockiert)? `leitbild(kennung, pfad)`: Adresse des Bilds,
        das ein Artikel heute zeigt, leer ohne."""
        self._gibt_es, self._leitbild = gibt_es, leitbild

    async def heute(self, bild: str, kennung: str, pfad: str) -> str:
        """Die Adresse, unter der das gespeicherte Bild des Artikels `pfad` heute zu haben ist."""
        if not bild.startswith(MEDIEN):
            return bild
        if not kennung:
            return ""
        _, _, datei = bild[len(MEDIEN):].partition("/")
        if datei and await asyncio.to_thread(self._gibt_es, kennung, unquote(datei)):
            return f"{MEDIEN}{quote(kennung)}/{datei}"
        return await self._leitbild(kennung, pfad)

    async def heute_alle(self, zeilen: list[dict], kennungen: dict[str, str]) -> list[str]:
        """Die Bilder zu Zeilen mit `bild`, `buch_name` und `pfad`, in ihrer Reihenfolge."""
        return list(await asyncio.gather(*(self.heute(z["bild"], kennungen[z["buch_name"]], z["pfad"]) for z in zeilen)))
