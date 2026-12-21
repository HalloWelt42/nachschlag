"""Der Bildholer als Job (HELF-537): er arbeitet in seinem eigenen Container und war bisher unsichtbar. Solange er große
Bilder holt, steht in der Jobliste ein Auftrag "Große Bilder holen" mit Fortschritt (geholt und noch offen seit Beginn
des Laufs), dem zuletzt geholten Bild und den Bildern, die es in der Quelle nicht gibt. Der Auftrag spiegelt nur den
Stand des Bildholers; er endet, sobald alles geholt ist oder der Bildholer ruht (Nacht, Platzgrenze, angehalten), und
kommt wieder, wenn er erneut holt. Abbrechen hält den Bildholer an; fortgesetzt wird in den Einstellungen."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from appkern.app.begleiter import Begleiter
from appkern.auftraege import Art, AuftragAbgebrochen, AuftragFehler, Auftraege, Kontext

from bildholer.modelle import Stand

from .dienst import Grossbilder

logger = logging.getLogger("nachschlag.bilder")

ART = "grossbilder"
#: so oft sieht Nachschlag nach, ob der Bildholer wieder holt
TAKT_S = 30.0
#: so oft gibt der laufende Auftrag den Stand des Bildholers weiter
SPIEGEL_S = 5.0


def zahl(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def schritt(geholt: int, offen: int, s: Stand) -> str:
    """Was gerade geschieht, in Worten."""
    teile = [f"{zahl(geholt)} geholt", f"{zahl(offen)} offen"]
    if s.zuletzt:
        teile.append(f"zuletzt {s.zuletzt[0].name}")
    if s.fehlgeschlagen:
        teile.append(f"{zahl(s.fehlgeschlagen)} in der Quelle nicht zu haben")
    return ", ".join(teile)


class Bilderjob(Begleiter):
    def __init__(self, auftraege: Auftraege, bilder: Grossbilder, *, takt_s: float = TAKT_S, spiegel_s: float = SPIEGEL_S,
                 schlafen: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        self._auftraege, self._bilder = auftraege, bilder
        self._takt, self._spiegel, self._schlafen = takt_s, spiegel_s, schlafen
        self._aufgabe: asyncio.Task | None = None
        auftraege.anmelden(Art(name=ART, titel="Große Bilder holen", arbeit=self._arbeit, gegenstand=lambda _e: "bildholer",
                               hoechstens=1, nach_neustart="fortsetzen", fortsetzbar=True, neustart_unschaedlich=True,
                               wiederholbar=False))

    async def starten(self) -> None:
        self._aufgabe = asyncio.create_task(self._wachen())

    async def stoppen(self) -> None:
        if self._aufgabe:
            self._aufgabe.cancel()

    async def pruefen(self) -> None:
        """Holt der Bildholer gerade? Dann ein Auftrag dafür (einer genügt: der Gegenstand ist immer derselbe)."""
        s = await self._bilder.stand()
        if s and s.zustand == "laeuft" and sum(s.offen.values()):
            await self._auftraege.einreihen(ART, {}, von="Bildholer")

    async def _wachen(self) -> None:
        while True:
            try:
                await self.pruefen()
            except Exception:  # noqa: BLE001 - beim nächsten Takt wieder
                logger.exception("Stand des Bildholers für die Jobliste")
            await self._schlafen(self._takt)

    async def _arbeit(self, k: Kontext) -> dict:
        try:
            while True:
                await k.pruefen()
                s = await self._bilder.stand()
                if s is None:
                    raise AuftragFehler("Der Bildholer antwortet nicht")
                if "beginn" not in k.zwischenstand:
                    await k.merken(beginn=s.geladen)
                geholt, offen = max(0, s.geladen - int(k.zwischenstand["beginn"])), sum(s.offen.values())
                if s.zustand != "laeuft" or not offen:
                    return {"geholt": geholt, "offen": offen, "nicht_zu_haben": s.fehlgeschlagen,
                            "grund": "alles Vorgemerkte geholt" if not offen else s.grund}
                await k.fortschritt(geholt / (geholt + offen), schritt(geholt, offen, s))
                await self._schlafen(self._spiegel)
        except AuftragAbgebrochen:
            await self._bilder.anhalten(True)
            raise
