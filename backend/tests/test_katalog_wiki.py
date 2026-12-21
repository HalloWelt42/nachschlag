"""Stufe 2 des Katalogs (HELF-541): ein Wiki kommt über seine Kategoriedatei in den Katalog. Gesucht wird vom
Grundgerüst abwärts, eine Seite steht in den Zielen ihrer nächstgelegenen Kategorien, Gliederungen wachsen nicht als
Unterkategorie, die Sicherheit sinkt je Schritt; abgebrochen bleibt der alte Stand, Urteile des Nutzers gelten."""

from __future__ import annotations

from pathlib import Path

import pytest

from appkern.auftraege import AuftragAbgebrochen

from app.eigenindex.ablage import Eigenindizes
from app.kategorien import schema as kschema
from app.katalog import abfrage, wiki
from app.katalog.ablage import Katalogablage
from app.katalog.job import Katalogjob
from app.modell.buch import Buch, Faehigkeiten

from test_katalog_job import Auftraege, Bibliothek, Kontext

KENNUNG = "wikipedia_de_all_maxi_2026-01"
# Kategorien: Nummer, Titel, Seiten darin
KATEGORIEN = [(1, "Staat", 2), (2, "Hunde", 1), (3, "Hunderasse", 2), (4, "Ort_in_Bayern", 1), (5, "Tier", 0),
              (6, "Tier_nach_Lebensraum", 0), (7, "Waldtier", 1), (8, "Wartung", 0)]
UNTER = [(5, 3), (3, 2), (5, 6), (6, 7), (1, 4)]       # Tier > Hunderasse > Hunde; Tier > nach Lebensraum > Waldtier
# Seiten: Nummer (Ordnung der Titel), Pfad, Titel, Kategorien
SEITEN = [(1, "Bayern", "Bayern", [4]), (2, "Dackel", "Dackel", [3, 1]), (3, "Hauptseite", "Hauptseite", []),
          (4, "Mops", "Mops", [2]), (5, "Pudel", "Pudel", [3]), (6, "Rehbock", "Rehbock", [7])]


def kategoriedatei(ordner: Path) -> Path:
    ordner.mkdir(parents=True, exist_ok=True)
    pfad = ordner / kschema.dateiname(KENNUNG)
    v = kschema.oeffnen(pfad)
    v.executemany("INSERT INTO kategorie (nr, titel, seiten) VALUES (?,?,?)", KATEGORIEN)
    v.executemany("INSERT INTO unterkategorie (ober, unter) VALUES (?,?)", UNTER)
    for nr, p, titel, kats in SEITEN:
        v.execute("INSERT INTO seite (nr, pfad, titel) VALUES (?,?,?)", (nr, p, titel))
        v.executemany("INSERT INTO seite_kategorie (kategorie, seite) VALUES (?,?)", [(k, nr) for k in kats])
    v.executescript(kschema.INDIZES)
    for s, w in (("fertig", "1"), ("fassung", str(kschema.FASSUNG)), ("namensraum", "Kategorie")):
        kschema.angabe_setzen(v, s, w)
    v.commit()
    v.close()
    return pfad


@pytest.fixture
def umgebung(tmp_path: Path):
    kategoriedatei(tmp_path / "kategorien")
    b = Buch(kennung=KENNUNG, name="wikipedia_de_all_maxi", titel="Wikipedia", art="enzyklopaedie", eintraege=6, artikel=6,
             medien=0, groesse=1, faehigkeiten=Faehigkeiten(titelindex=True, volltext=True, bilder=True, lesedesign=True))
    kategorien = Eigenindizes(lambda: str(tmp_path / "kategorien"), gueltig=kschema.gueltig)
    ablage = Katalogablage(lambda: str(tmp_path))
    j = Katalogjob(Auftraege(), ablage, Eigenindizes(lambda: str(tmp_path)), kategorien, Bibliothek([b]), lambda: True)
    return j, ablage, kategorien.datei


async def test_wiki_ordnet_ueber_den_naechsten_weg_ein(umgebung):
    j, ablage, datei = umgebung
    assert await j.pruefen() == [KENNUNG]
    assert await j._arbeit(Kontext(KENNUNG)) == {"seiten": 6, "ohne_einordnung": 1}     # die Hauptseite ohne Kategorie
    stand = abfrage.art_stand(ablage, "enzyklopaedie", 0.7)
    assert (stand.artikel, stand.ohne, stand.vorschlaege) == (6, 1, 0)
    tiere = abfrage.kategorie(ablage, "enzyklopaedie", "tiere", 0.7, datei)
    # Hunderasse wächst unter Tiere (Hunde darunter zählt dorthin), "Tier nach Lebensraum" gliedert nur: Waldtier wächst
    assert {u.name: u.artikel for u in tiere.unter} == {"Hunderasse": 2, "Waldtier": 1}
    assert [a.titel for a in tiere.artikel] == ["Mops", "Pudel", "Rehbock"] and tiere.gesamt == 3
    mops = next(a for a in tiere.artikel if a.titel == "Mops")
    assert (mops.pfad, mops.etikett, mops.sicherheit) == ("Mops", "Natur / Tiere / Hunderasse", 0.9)  # zwei Schritte
    # Dackel steht unter Staat (Tiefe 0) und Hunderasse (Tiefe 1): nur das Nächste zählt, also nur Staaten
    staaten = abfrage.kategorie(ablage, "enzyklopaedie", "staaten", 0.7, datei)
    assert [a.titel for a in staaten.artikel] == ["Bayern", "Dackel"]
    # Schwelle über 0,9: die weiten Wege werden Vorschläge
    assert abfrage.art_stand(ablage, "enzyklopaedie", 0.95).vorschlaege == 2                   # Mops und Rehbock
    assert await j.pruefen() == []


async def test_wiki_abbruch_laesst_alten_stand_und_urteile_gelten(umgebung, monkeypatch):
    j, ablage, datei = umgebung
    await j._arbeit(Kontext(KENNUNG))
    monkeypatch.setattr(wiki, "TAKT", 1)
    with pytest.raises(AuftragAbgebrochen):
        await j._arbeit(Kontext(KENNUNG, abbrechen_nach=2))
    assert abfrage.art_stand(ablage, "enzyklopaedie", 0.7).artikel == 6                     # alter Stand unverändert
    with ablage.datei("enzyklopaedie") as v:
        from app.katalog.ordnen import entscheiden
        from app.katalog.zaehlen import zaehlen
        entscheiden(v, "wikipedia_de_all_maxi", [KENNUNG], "Rehbock", "tiere/waldtier", "nein")
        wiki.entscheiden(v, KENNUNG, 6, "tiere/waldtier", "nein")
        zaehlen(v)
        v.commit()
    tiere = abfrage.kategorie(ablage, "enzyklopaedie", "tiere", 0.7, datei)
    assert tiere.gesamt == 2 and "Rehbock" not in [a.titel for a in tiere.artikel]
    assert abfrage.art_stand(ablage, "enzyklopaedie", 0.7).ohne == 2                       # einzige Kategorie verworfen
    # neu eingeordnet (etwa neue Regeln): das Urteil gilt weiter
    monkeypatch.setattr(wiki, "TAKT", 100)
    await j._arbeit(Kontext(KENNUNG))
    assert "Rehbock" not in [a.titel for a in abfrage.kategorie(ablage, "enzyklopaedie", "tiere", 0.7, datei).artikel]


def test_aeltere_datei_bekommt_beim_lesen_ihre_tabellen(tmp_path: Path):
    """Eine Datei aus Stufe 1 (ohne die Tabellen der Wikis) scheiterte im Betrieb an "no such table" und hielt damit die
    Prüfung aller fälligen Fassungen an."""
    import sqlite3
    (tmp_path / "katalog").mkdir()
    v = sqlite3.connect(tmp_path / "katalog" / "anleitung.sqlite")
    v.execute("CREATE TABLE stand (buch TEXT PRIMARY KEY, buchname TEXT, index_stand TEXT, geruest TEXT, ab INTEGER, fertig INTEGER, seiten INTEGER)")
    v.commit()
    v.close()
    ablage = Katalogablage(lambda: str(tmp_path))
    assert abfrage.art_stand(ablage, "anleitung", 0.7) is None
    with ablage.lesen("anleitung") as v:
        assert v.execute("SELECT count(*) FROM wikizahl").fetchone()[0] == 0


def _abschnittsweise(ablage, art, kennung, datei, anzahl):
    """Alle Artikel einer Kategorie in Abschnitten, wie die Seite sie beim Scrollen holt."""
    alle, nach = [], ""
    for _ in range(50):
        a = abfrage.kategorie(ablage, art, kennung, 0.7, datei, nach=nach, anzahl=anzahl)
        alle += [(x.buch, x.pfad) for x in a.artikel]
        if not a.weiter:
            return alle
        nach = a.weiter
    raise AssertionError("hört nicht auf")


async def test_abschnitte_ergeben_die_ganze_liste(umgebung):
    """HELF-541: beim Scrollen kommt jeder Artikel genau einmal, in derselben Folge wie in einem Stück."""
    j, ablage, datei = umgebung
    await j.pruefen()
    await j._arbeit(Kontext(KENNUNG))
    ganz = [(x.buch, x.pfad) for x in abfrage.kategorie(ablage, "enzyklopaedie", "natur", 0.7, datei, anzahl=200).artikel]
    assert len(ganz) >= 3
    for anzahl in (1, 2, 3):
        assert _abschnittsweise(ablage, "enzyklopaedie", "natur", datei, anzahl) == ganz
    with pytest.raises(abfrage.FalscheMarke):
        abfrage.kategorie(ablage, "enzyklopaedie", "natur", 0.7, datei, nach="kaputt!")
