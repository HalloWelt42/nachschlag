"""Der Job "Kategorien ordnen" (HELF-541): ordnet die Seiten einer Fassung stückweise in den Katalog ihrer Art, setzt
nach Abbruch fort, beginnt bei neuem Index von vorn, nimmt nicht mehr geltende Fassungen heraus; die Abfragen zählen
jeden Artikel im Ast einmal, Vorschläge liegen unter der Schwelle, Entscheidungen gelten über alle Fassungen."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from appkern.auftraege import AuftragAbgebrochen

from app.bibliothek import BuchFehlt
from app.eigenindex import schema
from app.eigenindex.ablage import Eigenindizes
from app.katalog import abfrage, job
from app.katalog.ablage import Katalogablage
from app.katalog.job import KatalogEingabe, Katalogjob
from app.katalog.ordnen import entscheiden
from app.katalog.zaehlen import zaehlen
from app.modell.buch import Archivstand, Bibliotheksstand, Buch, Faehigkeiten

DOKU = [("a/array", "array_map", "Programmiersprachen / PHP"), ("a/datum", "date", "Datum und Zeit"),
        ("a/json", "json_encode", "Daten und Datenbanken / Formate / JSON"), ("a/leer", "Startseite", ""),
        ("a/js", "Grundlegendes JavaScript", "Kurse / Grundlegendes JavaScript")]


def index_bauen(ordner: Path, kennung: str, seiten: list[tuple[str, str, str]]) -> Path:
    pfad = ordner / schema.dateiname(kennung)
    v = schema.oeffnen(pfad)
    for nr, (p, titel, rubrik) in enumerate(seiten, 1):
        v.execute("INSERT INTO seiten (nr, pfad, titel, rubrik, abdruck) VALUES (?,?,?,?,?)", (nr, p, titel, rubrik, f"d{nr}"))
    v.executemany("INSERT OR REPLACE INTO angaben VALUES (?,?)", [("fertig", "1"), ("fassung", str(schema.FASSUNG))])
    v.commit()
    v.close()
    return pfad


def buch(kennung: str, name: str, *, archiv: Archivstand | None = None) -> Buch:
    return Buch(kennung=kennung, name=name, titel=name, art="dokumentation", eintraege=1, artikel=1, medien=0, groesse=1,
                faehigkeiten=Faehigkeiten(titelindex=True, volltext=True, bilder=False, lesedesign=True), archiv=archiv)


class Bibliothek:
    def __init__(self, buecher: list[Buch]) -> None:
        self.buecher, self.fehler = buecher, []

    async def stand(self) -> Bibliotheksstand:
        return Bibliotheksstand(ordner="/buecher", buecher=self.buecher, fehler=self.fehler)

    async def buch(self, kennung: str) -> Buch:
        for b in self.buecher:
            if b.kennung == kennung:
                return b
        raise BuchFehlt(kennung)


class Auftraege:
    def __init__(self) -> None:
        self.arten, self.eingereiht = [], []

    def anmelden(self, *arten) -> None:
        self.arten += arten

    async def einreihen(self, art, eingabe, *, titel="", von=""):
        self.eingereiht.append(eingabe.buch)


class Kontext:
    def __init__(self, kennung: str, abbrechen_nach: int | None = None) -> None:
        self.eingabe, self.zwischenstand, self.schritte = KatalogEingabe(buch=kennung), {}, []
        self.abbrechen_nach = abbrechen_nach

    async def pruefen(self) -> None:
        if self.abbrechen_nach is not None and len(self.schritte) >= self.abbrechen_nach:
            raise AuftragAbgebrochen()

    async def fortschritt(self, anteil, text="", phase=None) -> None:
        self.schritte.append((anteil, text))

    async def merken(self, **werte) -> None:
        self.zwischenstand.update(werte)


@pytest.fixture
def umgebung(tmp_path: Path):
    index_bauen(tmp_path, "php_en_all_2026-01", DOKU)
    bib = Bibliothek([buch("php_en_all_2026-01", "php_en_all")])
    auftraege, ablage = Auftraege(), Katalogablage(lambda: str(tmp_path))
    j = Katalogjob(auftraege, ablage, Eigenindizes(lambda: str(tmp_path)), Eigenindizes(lambda: str(tmp_path / "kategorien")),
                   bib, lambda: True)
    return j, auftraege, ablage, bib, tmp_path


async def test_ordnet_ein_und_zaehlt_jeden_artikel_einmal(umgebung):
    j, auftraege, ablage, _bib, _p = umgebung
    assert await j.pruefen() == ["php_en_all_2026-01"]
    ergebnis = await j._arbeit(Kontext("php_en_all_2026-01"))
    assert ergebnis == {"seiten": 5, "ohne_einordnung": 1}
    stand = abfrage.art_stand(ablage, "dokumentation", 0.7)
    assert (stand.artikel, stand.ohne, stand.vorschlaege) == (5, 1, 1)       # Grundlegendes JavaScript nur als Wortfolge
    baum = {o.kennung: o for o in abfrage.baum(ablage, "dokumentation").ober}
    assert baum["sprachen"].artikel == 2                            # PHP und der Vorschlag JavaScript
    assert {u.name for u in baum["sprachen"].unter} == {"PHP", "JavaScript"}
    daten = abfrage.kategorie(ablage, "dokumentation", "daten", 0.7, lambda _b: None)
    assert [p.name for p in daten.pfad] == ["Daten und Datenbanken"] and daten.gesamt == 1
    assert daten.artikel[0].titel == "json_encode" and daten.unter[0].name == "Formate"
    vorschlaege = abfrage.kategorie(ablage, "dokumentation", abfrage.VORSCHLAEGE, 0.7, lambda _b: None)
    assert [(a.titel, a.vorschlag) for a in vorschlaege.artikel] == [("Grundlegendes JavaScript", True)]
    # fertig: nichts mehr fällig
    auftraege.eingereiht.clear()
    assert await j.pruefen() == []


async def test_setzt_nach_abbruch_fort_und_beginnt_bei_neuem_index_von_vorn(umgebung, monkeypatch):
    j, _a, ablage, _bib, ordner = umgebung
    monkeypatch.setattr(job, "STUECK", 2)
    with pytest.raises(AuftragAbgebrochen):
        await j._arbeit(Kontext("php_en_all_2026-01", abbrechen_nach=2))      # zwei Stücke, dann Abbruch
    with ablage.lesen("dokumentation") as v:
        assert v.execute("SELECT ab, seiten, fertig FROM stand").fetchone()[:] == (4, 4, 0)
    assert (await j._arbeit(Kontext("php_en_all_2026-01")))["seiten"] == 5     # setzt bei Seite 5 fort
    # neuer Index (anderer Zeitstempel): von vorn, ohne Doppel
    pfad = ordner / schema.dateiname("php_en_all_2026-01")
    os.utime(pfad, ns=(pfad.stat().st_atime_ns, pfad.stat().st_mtime_ns + 10**9))
    assert await j.pruefen() == ["php_en_all_2026-01"]
    assert (await j._arbeit(Kontext("php_en_all_2026-01")))["seiten"] == 5
    with ablage.lesen("dokumentation") as v:
        assert v.execute("SELECT count(*) FROM seite").fetchone()[0] == 5


async def test_entscheidung_gilt_ueber_fassungen_und_alte_fassung_geht(umgebung):
    j, _a, ablage, bib, ordner = umgebung
    await j._arbeit(Kontext("php_en_all_2026-01"))
    with ablage.datei("dokumentation") as v:
        entscheiden(v, "php_en_all", ["php_en_all_2026-01"], "a/js", "javascript", "nein")
        zaehlen(v)
        v.commit()
    stand = abfrage.art_stand(ablage, "dokumentation", 0.7)
    assert (stand.vorschlaege, stand.ohne) == (0, 2)                           # die einzige Kategorie verworfen: ohne Einordnung
    # neue Fassung; die alte ist ins Archiv ersetzt und fällt heraus, die Entscheidung gilt weiter
    index_bauen(ordner, "php_en_all_2026-02", DOKU)
    bib.buecher = [buch("php_en_all_2026-01", "php_en_all", archiv=Archivstand(grund="ersetzt", ersetzt_durch="php_en_all_2026-02")),
                   buch("php_en_all_2026-02", "php_en_all")]
    assert await j.pruefen() == ["php_en_all_2026-02"]
    await j._arbeit(Kontext("php_en_all_2026-02"))
    with ablage.lesen("dokumentation") as v:
        assert [z[0] for z in v.execute("SELECT DISTINCT buch FROM seite")] == ["php_en_all_2026-02"]
        assert v.execute("SELECT count(*) FROM zuordnung WHERE pfad='a/js' AND kategorie!='ohne'").fetchone()[0] == 0
    assert abfrage.fassungen(ablage, "dokumentation", "php_en_all") == ["php_en_all_2026-02"]


async def test_bei_fehlern_der_bibliothek_bleibt_alles(umgebung):
    j, _a, ablage, bib, _p = umgebung
    await j._arbeit(Kontext("php_en_all_2026-01"))
    bib.buecher, bib.fehler = [], ["php_en_all_2026-01.zim: kaputt"]
    await j.pruefen()
    assert abfrage.art_stand(ablage, "dokumentation", 0.7).artikel == 5


async def test_abschnitte_aus_eigenem_index(umgebung):
    """HELF-541: Bücher mit eigenem Index liefern beim Scrollen jeden Artikel genau einmal."""
    from test_katalog_wiki import _abschnittsweise
    j, _auftraege, ablage, _bib, _p = umgebung
    await j.pruefen()
    await j._arbeit(Kontext("php_en_all_2026-01"))
    ganz = [(x.buch, x.pfad) for x in abfrage.kategorie(ablage, "dokumentation", "sprachen", 0.7, lambda _b: None,
                                                          anzahl=200).artikel]
    assert len(ganz) == 2
    assert _abschnittsweise(ablage, "dokumentation", "sprachen", lambda _b: None, 1) == ganz
