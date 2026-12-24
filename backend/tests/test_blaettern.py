"""Blättern in der Suche (WIKI-112): alle Treffer einer Quelle sind erreichbar, nichts kommt doppelt, nichts fehlt; im Index
der Datei (Volltext des Buchs) wie im eigenen Index."""

from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
import buch as probebuch  # noqa: E402
from test_app import kellerwolke  # noqa: E402

from app.artikel import wege  # noqa: E402
from app.bibliothek import Bibliothek  # noqa: E402
from app.eigenindex import abfrage, aufbau, schema  # noqa: E402
from app.main import app_bauen  # noqa: E402

VIELE = "probeviele_de_all_2026-02"
ANZAHL = 130
JE_SEITE = 40


@pytest.fixture(scope="module")
def buecher(tmp_path_factory) -> Path:
    ordner = tmp_path_factory.mktemp("viele")
    probebuch.bauen_viele(ordner, ANZAHL)
    return ordner


@pytest.fixture
async def dienst(tmp_path: Path, buecher: Path):
    app = app_bauen(tmp_path / "daten", transport=httpx.MockTransport(kellerwolke))
    geruest = app.state.geruest
    await geruest.starten()
    await geruest.einstellungen.aendern({"buecher_ordner": str(buecher)})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        await c.post("/api/v1/einrichtung", json={"kellerwolke_adresse": "http://kw.test", "kellerwolke_schluessel": "kw_app_x"})
        token = (await c.post("/api/v1/anmeldung", json={"kennung": "probe", "passwort": "geheim"})).json()["token"]
        c.headers["X-Kellerwolke-Sitzung"] = token
        yield c
    await geruest.stoppen()


async def test_alle_treffer_ueber_abschnitte(dienst):
    gesehen: list[str] = []
    ab: int | None = 0
    abschnitte = 0
    while ab is not None:
        s = (await dienst.get("/api/v1/suche", params={"frage": "Marder", "buecher": VIELE, "anzahl": JE_SEITE, "ab": ab})).json()
        gesehen += [t["pfad"] for t in s["treffer"]]
        assert s["weiter"] is None or s["weiter"] > ab
        ab, abschnitte = s["weiter"], abschnitte + 1
    assert len(gesehen) == len(set(gesehen)) == ANZAHL
    assert abschnitte == 4                                             # 40, 40, 40, 10: danach fragt niemand mehr


async def test_ohne_versatz_wie_bisher(dienst):
    s = (await dienst.get("/api/v1/suche", params={"frage": "Marder", "buecher": VIELE, "anzahl": 5})).json()
    assert len(s["treffer"]) == 5 and s["weiter"] is None and s["index_gesamt"] >= 100


def test_eigener_index_in_abschnitten(buecher, tmp_path):
    bib = Bibliothek(lambda: str(buecher))
    archiv, buch = bib.geoeffnet(VIELE)
    ziel = tmp_path / schema.dateiname(VIELE)
    assert aufbau.bauen(archiv, buch, wege(bib), ziel).fertig
    for frage in ("Marder", "Revier"):                                 # nur Volltext; Wortanfang (129 Titel) und Volltext
        ganz, gesamt = abfrage.suchen(ziel, frage, 1000)
        teile = [f for ab in range(0, ANZAHL + JE_SEITE, JE_SEITE) for f in abfrage.suchen(ziel, frage, JE_SEITE, ab)[0]]
        assert [f.pfad for f in teile] == [f.pfad for f in ganz]
        assert len({f.pfad for f in ganz}) == len(ganz) == gesamt >= ANZAHL - 1
        assert abfrage.suchen(ziel, frage, JE_SEITE, len(ganz)) == ([], gesamt)
