"""HELF-542: die Bedeutungssuche kennt ihre Bücher aus der Bücherliste des Fundus. Durchsuchbar ist ein Buch mit Ort, das
nicht aus ist und das Nachschlag selbst hat (über den Dateinamen ohne Datum, jüngste Fassung)."""

import asyncio

import httpx

from appkern.verbund import VerbundFehler

from app.suche.anbindung import Bedeutungsanbindung, Buchort


def ort(sammlung: str, vorsilbe: str) -> dict:
    return {"sammlung": sammlung, "vorsilbe": vorsilbe}


BUECHER = {"buecher": [
    {"buch": "wikipedia_de_all_maxi", "zustand": "an", "ort": ort("s-wiki", "wikipedia:de/")},
    {"buch": "devdocs_en_php", "zustand": "ruht", "ort": ort("s-php", "zim:devdocs_en_php/")},     # ruht: bleibt durchsuchbar
    {"buch": "klexikon_de_all_maxi", "zustand": "aus", "ort": ort("s-klex", "zim:klexikon_de_all_maxi/")},
    {"buch": "fremd_de_all", "zustand": "an", "ort": ort("s-fremd", "zim:fremd_de_all/")},       # hat Nachschlag nicht
    {"buch": "wikibooks_de_all_maxi", "zustand": "an", "ort": None},                            # noch nichts eingebettet
    {"buch": "wikiversity_de_all_maxi", "zustand": "an", "ort": ort("s-uni", "")}]}              # ohne Vorsilbe: unklar


class Fundus:
    """Nachgestellter Verbund zum Fundus: antwortet wie dessen Wege, oder ist weg; `zoegern` hält die Liste auf."""

    def __init__(self) -> None:
        self.da = True
        self.zoegern = asyncio.Event()
        self.zoegern.set()
        self.listen = 0

    async def anfrage(self, methode: str, adresse: str, pfad: str, **art) -> httpx.Response:
        if not self.da:
            raise VerbundFehler("Fundus nicht erreichbar")
        if pfad == "/api/v1/zimbuecher":
            self.listen += 1
            await self.zoegern.wait()
            return httpx.Response(200, json=BUECHER)
        raise VerbundFehler("nicht da", 404)


BIBLIOTHEK = ["wikipedia_de_all_maxi_2026-01", "wikipedia_de_all_maxi_2026-10", "devdocs_en_php_2026-02",
              "klexikon_de_all_maxi_2026-11", "wikibooks_de_all_maxi_2026-10", "wikiversity_de_all_maxi_2026-10"]


def anbindung(fundus: Fundus, adresse: str = "http://fundus.test") -> Bedeutungsanbindung:
    async def kennung_zum_buch(buch: str) -> str:
        return max((k for k in BIBLIOTHEK if k.rsplit("_", 1)[0] == buch), default="")

    return Bedeutungsanbindung(lambda: fundus, lambda: adresse, kennung_zum_buch)


async def test_buecher_aus_der_liste_des_fundus():
    a = anbindung(Fundus())
    await a.abgleichen()
    assert a.orte() == [Buchort("wikipedia_de_all_maxi_2026-10", "s-wiki", "wikipedia:de/"),
                        Buchort("devdocs_en_php_2026-02", "s-php", "zim:devdocs_en_php/")]


async def test_ohne_adresse_keine_buecher():
    a = anbindung(Fundus(), adresse=" ")
    await a.abgleichen()
    assert a.orte() == []


async def test_ohne_fundus_bleibt_es_beim_letzten_stand():
    f = Fundus()
    a = anbindung(f)
    await a.abgleichen()
    f.da = False
    await a.abgleichen()
    assert len(a.orte()) == 2                       # ein kurzer Ausfall nimmt die Anbindung nicht weg


async def test_start_wartet_nicht_auf_den_fundus():
    """WIKI-86: der Start ist sofort fertig, auch wenn der Fundus lange braucht; der Abgleich kommt im Hintergrund nach.
    Neue Zugänge beim Start stoßen keinen zweiten Abgleich an, einer danach schon."""
    f = Fundus()
    f.zoegern.clear()
    a = anbindung(f)
    await asyncio.wait_for(a.starten(), 0.1)
    await asyncio.sleep(0.01)                           # wie beim Start: andere Dienste warten, der Abgleich beginnt
    await asyncio.wait_for(a.verbunden(), 0.1)
    await asyncio.sleep(0.01)
    assert a.orte() == [] and f.listen == 1             # bis zum ersten Abgleich: nur der Index
    f.zoegern.set()
    await asyncio.sleep(0.01)
    assert len(a.orte()) == 2 and f.listen == 1
    await a.verbunden()
    await asyncio.sleep(0.01)
    assert f.listen == 2
    await a.stoppen()
