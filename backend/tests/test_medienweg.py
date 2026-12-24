"""Gespeicherte Bildadressen zeigen beim Lesen auf die heutige Fassung des Buchs (WIKI-97). Fehlt das Bild dort, gilt das
heutige Leitbild des Artikels, sonst keins: eine gespeicherte Adresse führt nie auf 404 (WIKI-123)."""

from pathlib import Path

import pytest

from appkern.datenbank import Datenbank

from app.medienweg import MEDIEN, Bildwege
from app.meins import Meins
from app.modell.meins import Lesestand, Merken, NotizNeu
from app.modell.themen import EintragNeu, ThemaNeu
from app.themen import Themen

ALT, NEU = "wiki_2026-01", "wiki_2026-12"
FUCHS = f"{MEDIEN}{NEU}/_assets_/b/Fuchs_neu.jpg"
#: was in der neuen Fassung steht (echte Pfade, unverschlüsselt)
VORHANDEN = {(NEU, "_assets_/a/Igel_(x) 1.jpg")}


async def leitbild(kennung: str, pfad: str) -> str:
    return FUCHS if (kennung, pfad) == (NEU, "Rotfuchs") else ""


@pytest.fixture
def bilder() -> Bildwege:
    return Bildwege(lambda kennung, pfad: (kennung, pfad) in VORHANDEN, leitbild)


async def test_bild_in_der_neuen_fassung(bilder):
    alt = f"{MEDIEN}{ALT}/_assets_/a/Igel_%28x%29%201.jpg"
    assert await bilder.heute(alt, NEU, "Igel") == f"{MEDIEN}{NEU}/_assets_/a/Igel_%28x%29%201.jpg"


async def test_fehlendes_bild_wird_zum_leitbild(bilder):
    weg = f"{MEDIEN}{ALT}/_assets_/a/Fuchs_alt.jpg"
    assert await bilder.heute(weg, NEU, "Rotfuchs") == FUCHS
    assert await bilder.heute(weg, NEU, "Ohne Bild") == ""             # kein Bild statt 404
    assert await bilder.heute(f"{MEDIEN}{NEU}/_assets_/a/Fuchs_alt.jpg", NEU, "Rotfuchs") == FUCHS   # auch schon umgeschrieben


async def test_ohne_buch_und_fremde_adressen(bilder):
    assert await bilder.heute(f"{MEDIEN}{ALT}/a.jpg", "", "Igel") == ""
    assert await bilder.heute("https://example.org/x.png", "", "Igel") == "https://example.org/x.png"
    assert await bilder.heute("", NEU, "Rotfuchs") == ""               # ohne Bild gespeichert bleibt ohne


async def test_alle_listen_nach_neuer_fassung(tmp_path: Path, bilder):
    """Merkzettel, Verlauf, Lesestand, Notizen und Themen zeigen nach dem Umschalten das heutige Bild."""
    async def name(_k): return "wiki"
    async def kennung(_n): return NEU
    weg = f"{MEDIEN}{ALT}/_assets_/a/Fuchs_alt.jpg"
    db = await Datenbank(tmp_path / "b.sqlite").oeffnen()
    try:
        meins, themen = Meins(db, name, kennung, bilder), Themen(db, name, kennung, bilder)
        await meins.starten()
        await themen.starten()
        artikel = {"buch": ALT, "pfad": "Rotfuchs", "titel": "Rotfuchs", "bild": weg}
        await meins.merken("k", Merken(**artikel))
        await meins.lesestand("k", Lesestand(**artikel, anteil=0.5, sekunden=1))
        await meins.notieren("k", NotizNeu(**artikel, text="schlau"))
        t = await themen.anlegen("k", ThemaNeu(titel="Tiere"))
        await themen.eintragen("k", t.id, EintragNeu(**artikel))
        await themen.eintragen("k", t.id, EintragNeu(**{**artikel, "pfad": "Ohne Bild", "titel": "Ohne Bild"}))
        assert [e.bild for e in await meins.merkzettel("k")] == [FUCHS]
        assert [e.bild for e in await meins.verlauf("k")] == [FUCHS]
        assert (await meins.lesestand_von("k", NEU, "Rotfuchs")).bild == FUCHS
        assert [n.bild for n in await meins.notizen("k")] == [FUCHS]
        assert [e.bild for e in (await themen.thema("k", t.id)).eintraege] == [FUCHS, ""]
        assert (await themen.liste("k"))[0].bilder == [FUCHS]
    finally:
        await db.schliessen()
