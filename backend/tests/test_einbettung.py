"""Einbettung der Bücher, aus Nachschlag bedient (HELF-542, Stufe 6): Zusammenfassen von Büchern und Reihenfolge des
Fundus, Umsortieren nur unter den Büchern."""

import pytest

from app.suche.einbettung import Einbettungsfehler, umsortieren, zusammenfassen

#: Reihenfolge des Fundus: Web-Doku, zwei Bücher, ein Ordner, ein drittes Buch
PLAETZE = [{"platz": 1, "kennung": "web", "zustand": "fertig", "anteil": 1.0},
           {"platz": 2, "kennung": "q-wiki", "zustand": "fertig", "anteil": 1.0},
           {"platz": 3, "kennung": "q-kodex", "zustand": "wartet", "anteil": 0.97, "ende": "2026-12-22T14:11:00+01:00"},
           {"platz": 4, "kennung": "ordner", "zustand": "fertig", "anteil": 1.0},
           {"platz": 5, "kennung": "q-klex", "zustand": "rechnet", "anteil": 0.1}]
BUECHER = [{"buch": "klexikon_de_all_maxi", "titel": "Klexikon", "zustand": "an", "rang": 5, "quelle": "q-klex",
            "ort": {"sammlung_name": "Klexikon", "collection": "c3", "vektorspeicher": "https://l/v1/dienste/vektorspeicher-klein",
                    "modell": "bge-m3", "dimension": 1024},
            "fassungen": [{"fassung": "klexikon_de_all_maxi_2026-11", "zustand": "laeuft", "artikel": 3672, "zugefuehrt": 1104}]},
           {"buch": "wikipedia_de_all_maxi", "titel": "Wikipedia", "zustand": "an", "quelle": "q-wiki", "rang": 99,
            "ort": {"sammlung_name": "Wikipedia", "vektorspeicher": "https://l/v1/dienste/vektorspeicher"}},
           {"buch": "lastcodex.org_de_all", "titel": "Kodex", "zustand": "an", "rang": 3, "quelle": "q-kodex", "ort": {}},
           {"buch": "wikibooks_de_all_maxi", "titel": "Wikibooks", "zustand": "aus", "rang": None, "ort": None}]


#: wie ein Fundus vor 0.43: ohne `quelle`, nur mit Rang
OHNE_QUELLE = [{k: v for k, v in b.items() if k != "quelle"} for b in BUECHER]


def test_zusammenfassen_ordnet_nach_der_reihe():
    """Die Quelle kommt aus `quelle`, sonst über den Rang; Plätze zählen nur die Bücher, die übrigen folgen ohne Platz."""
    assert [(b.buch, b.platz) for b in zusammenfassen(OHNE_QUELLE, PLAETZE)][:1] == [("lastcodex.org_de_all", 1)]
    e = {b.buch: b for b in zusammenfassen(BUECHER, PLAETZE)}
    assert e["klexikon_de_all_maxi"].verschiebbar and not e["wikibooks_de_all_maxi"].verschiebbar
    assert [b.buch for b in zusammenfassen(BUECHER, PLAETZE)] == [
        "wikipedia_de_all_maxi", "lastcodex.org_de_all", "klexikon_de_all_maxi", "wikibooks_de_all_maxi"]
    assert (e["wikipedia_de_all_maxi"].platz, e["lastcodex.org_de_all"].platz, e["klexikon_de_all_maxi"].platz) == (1, 2, 3)
    assert e["wikibooks_de_all_maxi"].platz is None and e["wikibooks_de_all_maxi"].ort is None
    assert e["klexikon_de_all_maxi"].ort.speicher == "klein" and e["wikipedia_de_all_maxi"].ort.speicher == "gross"
    assert e["klexikon_de_all_maxi"].lauf == "rechnet" and e["lastcodex.org_de_all"].ende is not None
    assert e["klexikon_de_all_maxi"].fassungen[0].zugefuehrt == 1104


@pytest.mark.parametrize(("buch", "wohin", "erwartet"), [
    ("klexikon_de_all_maxi", "vorn", ["web", "q-klex", "q-wiki", "ordner", "q-kodex"]),
    ("klexikon_de_all_maxi", "vor", ["web", "q-wiki", "q-klex", "ordner", "q-kodex"]),
    ("wikipedia_de_all_maxi", "zurueck", ["web", "q-kodex", "q-wiki", "ordner", "q-klex"]),
    ("wikipedia_de_all_maxi", "ende", ["web", "q-kodex", "q-klex", "ordner", "q-wiki"]),
])
def test_umsortieren_nur_unter_buechern(buch, wohin, erwartet):
    """Web-Doku und Ordner bleiben auf ihren Plätzen; die Bücher tauschen nur ihre."""
    assert umsortieren(BUECHER, PLAETZE, buch, wohin) == erwartet


def test_umsortieren_ohne_aenderung_und_ausserhalb_der_reihe():
    assert umsortieren(BUECHER, PLAETZE, "wikipedia_de_all_maxi", "vorn") is None
    assert umsortieren(BUECHER, PLAETZE, "klexikon_de_all_maxi", "ende") is None
    with pytest.raises(Einbettungsfehler) as f:
        umsortieren(BUECHER, PLAETZE, "wikibooks_de_all_maxi", "vor")
    assert f.value.status == 409


def test_ohne_quelle_wird_nicht_umsortiert():
    """Fundus vor 0.43: der Rang zeigt die Reihe, die Pfeile bleiben gesperrt."""
    assert not any(b.verschiebbar for b in zusammenfassen(OHNE_QUELLE, PLAETZE))
    with pytest.raises(Einbettungsfehler) as f:
        umsortieren(OHNE_QUELLE, PLAETZE, "klexikon_de_all_maxi", "vorn")
    assert f.value.status == 409 and "0.43" in f.value.meldung


async def test_letzter_guter_stand_bleibt_bei_stoerung():
    """Antwortet der Fundus kurz nicht, bleibt der letzte gute Stand mit dem Grund stehen; ohne ihn: nicht erreichbar."""
    import httpx

    from appkern.verbund import VerbundFehler
    from app.suche.einbettung import Einbettung

    class Verbund:
        stoerung = False

        async def anfrage(self, methode, adresse, pfad, **art):
            if self.stoerung:
                raise VerbundFehler("nicht erreichbar (ReadTimeout)")
            daten = {"buecher": BUECHER} if pfad.endswith("zimbuecher") else {"plaetze": PLAETZE}
            return httpx.Response(200, json=daten)

    v = Verbund()
    e = Einbettung(lambda: v, lambda: "https://fundus.test")
    assert (await e.stand()).erreichbar
    v.stoerung = True
    gehalten = await e.stand(neu=True)
    assert gehalten.erreichbar and gehalten.buecher and "ReadTimeout" in gehalten.meldung
    ohne = Einbettung(lambda: v, lambda: "https://fundus.test")
    assert not (await ohne.stand()).erreichbar
