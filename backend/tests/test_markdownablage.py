"""WIKI-23: Notizen je Artikel und Themen als Markdown in der Ablage (Kellerwolke oder Datenordner, WIKI-11); ohne
Notizen geht die Datei weg, abgeschaltet schreibt nichts, Verweise führen zurück in Nachschlag."""

from pathlib import Path

import pytest
from ablage_probe import Speicher
from appkern.datenbank import Datenbank

from app.ablagepfade import Ablagepfade
from app.markdownablage import Markdownablage, notizen_md, thema_md
from app.modell.artikel import Beleg
from app.modell.meins import Notiz, Notizartikel
from app.modell.themen import Bereich, Thema, Themeneintrag


def notiz(text: str, zitat: str = "", **weiter) -> Notiz:
    return Notiz(id=text or zitat, buch_name="wikipedia_de_all", buch="wikipedia_de_all_2026-10", pfad="Saturn_(Planet)",
                 titel="Saturn (Planet)", zitat=zitat, text=text, angelegt="2026-11-08T10:00", geaendert="2026-11-08T10:00",
                 **weiter)


@pytest.fixture
async def pfade(tmp_path: Path):
    db = await Datenbank(tmp_path / "p.sqlite").oeffnen()
    p = Ablagepfade(db)
    await p.starten()
    yield p
    await db.schliessen()


async def keine():
    return []


def test_darstellung():
    md = notizen_md("Saturn (Planet)", "wikipedia_de_all", "https://n.test/lesen/x/Saturn",
                    [notiz("Ringe aus Eis", "Die Ringe bestehen\nvor allem aus Eis", abschnitt="Ringe",
                           belege=[Beleg(nummer=3, text="NASA", url="https://nasa.gov")])])
    assert md.startswith("# Saturn (Planet)") and "([Artikel öffnen](https://n.test/lesen/x/Saturn))" in md
    assert "### Ringe" in md and "> Die Ringe bestehen\n> vor allem aus Eis" in md and "- Beleg [3]: NASA https://nasa.gov" in md
    t = Thema(id="t", titel="Planeten", beschreibung="Unser Sonnensystem", angelegt="2026-11-08",
              bereiche=[Bereich(id="b", titel="Gasriesen", platz=0)],
              eintraege=[Themeneintrag(id="e", bereich="b", buch_name="wikipedia_de_all", buch="wikipedia_de_all_2026-10",
                                       pfad="Saturn_(Planet)", titel="Saturn (Planet)", platz=0)])
    md = thema_md(t, [notiz("Ringe aus Eis")], "- Saturn. In: Wikipedia.", "https://n.test")
    assert "## Gasriesen" in md and "- [Saturn (Planet)](https://n.test/lesen/wikipedia_de_all_2026-10/Saturn_%28Planet%29)" in md
    assert "  - Ringe aus Eis" in md and "## Literatur" in md and "Ohne Bereich" not in md


async def test_ablage_nach_aenderung_und_alle(pfade):
    kw, bestand, an = Speicher(), [notiz("eins"), notiz("zwei", "Stelle")], {"wert": True}

    async def notizen(konto, buch, pfad):
        return list(bestand)

    a = Markdownablage(lambda: kw, pfade, notizen, keine, lambda: "https://n.test", lambda: an["wert"])
    datei = "Notizen/wikipedia_de_all/Saturn (Planet).md"
    await a.nach_aenderung("k", bestand[0])
    assert b"eins" in kw.dateien[datei] and b"zwei" in kw.dateien[datei]
    bestand.clear()
    await a.nach_aenderung("k", notiz("eins"))                 # letzte Notiz gelöscht: Datei in den Papierkorb
    assert datei not in kw.dateien and kw.geloescht == [datei]
    an["wert"] = False
    bestand.append(notiz("drei"))
    await a.nach_aenderung("k", bestand[0])                    # abgeschaltet: nichts
    assert kw.dateien == {}
    assert await a.alle_ablegen("k") == (1, "Apps/Nachschlag/Notizen") and datei in kw.dateien


class Bestand:
    """Notizen mehrerer Konten, wie Meins sie liefert."""

    def __init__(self) -> None:
        self.je_konto: dict[str, list[Notiz]] = {}

    async def notizen(self, konto, buch, pfad):
        return [n for n in self.je_konto.get(konto, []) if not buch or n.pfad == pfad]

    async def artikel(self):
        return list({(k, n.buch_name, n.pfad): Notizartikel(konto=k, buch_name=n.buch_name, pfad=n.pfad, titel=n.titel)
                     for k, liste in self.je_konto.items() for n in liste}.values())


def zu(pfad: str, titel: str, text: str) -> Notiz:
    return notiz(text).model_copy(update={"pfad": pfad, "titel": titel})


async def test_gleiche_titel_ueberschreiben_sich_nicht(pfade):
    """WIKI-118: gleicher Titel, zwei Konten, "A/B" gegen "A:B"; Löschen und Umbenennen trifft nur die eigene Datei."""
    kw, b = Speicher(), Bestand()
    a = Markdownablage(lambda: kw, pfade, b.notizen, b.artikel, lambda: "", lambda: True)
    b.je_konto = {"k1": [zu("AB1", "A/B", "eins"), zu("AB2", "A:B", "zwei"), zu("AB3", "a b", "drei")], "k2": [zu("AB1", "A/B", "vier")]}
    await a.starten()
    for konto, liste in b.je_konto.items():
        for n in liste:
            await a.nach_aenderung(konto, n)
    assert len(kw.dateien) == 4
    for text in (b"eins", b"zwei", b"drei", b"vier"):
        assert sum(text in d for d in kw.dateien.values()) == 1
    vorher = dict(kw.dateien)
    weg = b.je_konto["k2"].pop()
    await a.nach_aenderung("k2", weg)                                         # letzte Notiz des zweiten Kontos
    assert len(kw.geloescht) == 1 and b"vier" in vorher[kw.geloescht[0]] and len(kw.dateien) == 3
    b.je_konto["k1"][0] = zu("AB1", "Ganz neuer Titel", "eins")
    await a.nach_aenderung("k1", b.je_konto["k1"][0])                         # der Titel ändert sich, die Datei bleibt
    assert set(kw.dateien) == set(vorher) - set(kw.geloescht)
    assert (await a.alle_ablegen("k1"))[0] == 3 and len(kw.dateien) == 3


async def test_vorhandene_dateien_bleiben(pfade):
    """Umstellung: eindeutig Zugeordnetes behält den Namen; was mehrere beanspruchen, bleibt unberührt liegen."""
    kw, b = Speicher(), Bestand()
    kw.dateien = {"Notizen/wikipedia_de_all/Mars.md": b"alt", "Notizen/wikipedia_de_all/Saturn.md": b"gemischt"}
    b.je_konto = {"k1": [zu("Mars", "Mars", "m"), zu("Saturn", "Saturn", "s1")], "k2": [zu("Saturn", "Saturn", "s2")]}
    a = Markdownablage(lambda: kw, pfade, b.notizen, b.artikel, lambda: "", lambda: True)
    await a.starten()
    await a.alle_ablegen("k1")
    await a.alle_ablegen("k2")
    assert b"\nm\n" in kw.dateien["Notizen/wikipedia_de_all/Mars.md"] and kw.dateien["Notizen/wikipedia_de_all/Saturn.md"] == b"gemischt"
    assert len(kw.dateien) == 4 and kw.geloescht == []


async def test_themen_gleichen_titels(pfade):
    kw, b = Speicher(), Bestand()
    a = Markdownablage(lambda: kw, pfade, b.notizen, b.artikel, lambda: "", lambda: True)
    orte = [await a.thema_ablegen(k, Thema(id=k, titel="Planeten", angelegt="1"), "") for k in ("t1", "t2", "t1")]
    assert orte[0] == orte[2] != orte[1] and len(kw.dateien) == 2
