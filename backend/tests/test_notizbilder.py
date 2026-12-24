"""WIKI-120: Bilder an Notizen, gleichzeitig angefügt und entfernt: Liste und Dateien passen danach zusammen."""

import asyncio
from pathlib import Path

import pytest
from ablage_probe import Speicher
from appkern.datenbank import Datenbank
from bildwege_nachbau import ohne_buch

from app.meins.bilder import BildFehler, Notizbilder
from app.meins.speicher import Meins
from app.modell.meins import NotizNeu

PNG = b"\x89PNG\r\n\x1a\n"


class Langsam(Speicher):
    """Eine Ablage, die zwischendurch andere zum Zug kommen lässt, wie die Kellerwolke über das Netz."""

    async def schreiben(self, pfad, daten, **weiter):
        await asyncio.sleep(0.002)
        e = await super().schreiben(pfad, daten, **weiter)
        await asyncio.sleep(0.002)
        return e

    async def loeschen(self, kennung):
        await asyncio.sleep(0.003)
        return await super().loeschen(kennung)


async def gleich(name):
    return name


@pytest.fixture
async def stand(tmp_path: Path):
    db = await Datenbank(tmp_path / "n.sqlite").oeffnen()
    meins = Meins(db, gleich, gleich, ohne_buch())
    await meins.starten()
    kw = Langsam()
    n = await meins.notieren("k", NotizNeu(buch="wp", pfad="Saturn", titel="Saturn", text="Ringe"))
    yield meins, Notizbilder(meins, lambda: kw), kw, n.id
    await db.schliessen()


async def passt(meins, kw, n):
    """Die Bilder der Notiz; geprüft: zu jedem gehört eine Datei und zu jeder Datei ein Bild."""
    bilder = (await meins.notiz("k", n)).bilder
    assert {b.knoten for b in bilder} == set(kw.dateien)
    return bilder


async def test_zugleich_anfuegen(stand):
    meins, bilder, kw, n = stand
    await asyncio.gather(*(bilder.anfuegen("k", n, f"{i}.png", PNG) for i in range(8)))
    assert {b.name for b in await passt(meins, kw, n)} == {f"{i}.png" for i in range(8)}


async def test_liste_ohne_riegel_ist_atomar(stand):
    """Auch am Speicher selbst geht nichts verloren, etwa wenn ein zweiter Weg die Liste ändert."""
    meins, bilder, kw, n = stand
    alte = [(await bilder.anfuegen("k", n, f"{i}.png", PNG)).bilder[-1] for i in range(4)]
    neue = [b.model_copy(update={"id": f"neu{i}"}) for i, b in enumerate(alte)]
    await asyncio.gather(*(meins.bild_entfernen("k", n, b.id) for b in alte), *(meins.bild_anfuegen("k", n, b) for b in neue))
    assert {b.id for b in (await meins.notiz("k", n)).bilder} == {b.id for b in neue}


async def test_anfuegen_und_letztes_entfernen(stand):
    meins, bilder, kw, n = stand
    alt = (await bilder.anfuegen("k", n, "alt.png", PNG)).bilder[0]
    await asyncio.gather(bilder.entfernen("k", n, alt.id), bilder.anfuegen("k", n, "neu.png", PNG))
    assert [b.name for b in await passt(meins, kw, n)] == ["neu.png"]


async def test_zugleich_entfernen(stand):
    meins, bilder, kw, n = stand
    a, b, c = [(await bilder.anfuegen("k", n, x, PNG)).bilder[-1] for x in ("a.png", "b.png", "c.png")]
    ergebnis = await asyncio.gather(*(bilder.entfernen("k", n, x.id) for x in (a, b, a)), return_exceptions=True)
    assert [type(e) for e in ergebnis] == [type(None), type(None), BildFehler]
    assert [x.id for x in await passt(meins, kw, n)] == [c.id]


async def test_notiz_loeschen_waehrend_ein_bild_kommt(stand):
    meins, bilder, kw, n = stand
    await bilder.anfuegen("k", n, "alt.png", PNG)
    ergebnis = await asyncio.gather(bilder.anfuegen("k", n, "neu.png", PNG), bilder.notiz_loeschen("k", n),
                                    bilder.anfuegen("k", n, "zu spaet.png", PNG), return_exceptions=True)
    assert isinstance(ergebnis[2], BildFehler) and kw.dateien == {} and await meins.notiz("k", n) is None


async def test_wiederholtes_anlegen_bleibt_eine_notiz(stand):
    """WIKI-116: ging die Antwort verloren, legt der zweite Versuch mit derselben Kennung nichts doppelt an."""
    meins, *_ = stand
    neu = NotizNeu(id="6b1f7f5e-0f0c-4f0e-9f39-3a3a2f1f7a11", buch="wp", pfad="Mars", titel="Mars", text="rot")
    eins = await meins.notieren("k", neu)
    zwei = await meins.notieren("k", neu.model_copy(update={"text": "rot und kalt"}))
    assert eins.id == zwei.id and [n.text for n in await meins.notizen("k", "wp", "Mars")] == ["rot und kalt"]
