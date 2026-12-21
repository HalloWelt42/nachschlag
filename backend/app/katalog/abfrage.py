"""Lesen aus dem Katalog (HELF-541) für die Seite Kategorien. Die Zahl der Artikel je Kategorie (ganzer Ast, jede Seite
einmal) steht vorberechnet in `zahl` (ordnen.zaehlen); Listen und Filter je Buch fragen den Ast hier ab. Was unter der
Schwelle liegt und nicht vom Nutzer entschieden ist, ist ein Vorschlag.

Die Artikel einer Kategorie kommen aus zwei Quellen: den Seiten der Bücher mit eigenem Index (`zuordnung`, mit Titel)
und den Wikis (`wikiseite`, nur Nummern; Titel und Pfad aus der Kategoriedatei, `Kategoriedatei`). Jede Quelle liefert
in der Ordnung der Titel, gemischt wird beim Lesen."""

from __future__ import annotations

import heapq
import itertools
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

from ..kategorien.schema import ordnung
from ..modell.buch import Art
from . import wiki
from .ablage import Katalogablage
from .modelle import Buchzahl, Kategorieansicht, Katalogart, Katalogartikel, Katalogbaum, Oberkategorie, Pfadteil, Unterkategorie
from .ordnen import OHNE

#: die Kategoriedatei einer Fassung (WIKI-75); keine: None
Kategoriedatei = Callable[[str], Path | None]

#: die Sicht aller Vorschläge einer Art (keine Kategorie des Baums)
VORSCHLAEGE = "vorschlaege"
#: ab diesem Anteil an den Seiten eines Buchs gilt ein Ast als dicht (gemessen: Geographie, ein Fünftel der deutschen
#: Wikipedia, 1,2 s sortiert, Tiere 0,01 s)
DICHT = 0.01
#: so viele Unterkategorien zeigt eine Oberkategorie in der Übersicht
UNTER_IN_UEBERSICHT = 5

_AST = """WITH RECURSIVE ast(k) AS (SELECT ? UNION ALL SELECT kennung FROM kategorie JOIN ast ON ober = k)"""
_UNSICHER = "z.sicherheit < ? AND z.herkunft NOT IN ('offen', 'nutzer')"


class KeineKategorie(LookupError):
    pass


def _zahl(v: sqlite3.Connection, kennung: str) -> int:
    z = v.execute("SELECT artikel FROM zahl WHERE kennung=?", (kennung,)).fetchone()
    return int(z[0]) if z else 0


def art_stand(ablage: Katalogablage, art: Art, schwelle: float) -> Katalogart | None:
    with ablage.lesen(art) as v:
        if v is None:
            return None
        artikel = v.execute("SELECT coalesce(sum(seiten), 0) FROM stand").fetchone()[0]
        if not artikel:
            return None
        vorschlaege = v.execute(f"SELECT count(*) FROM zuordnung z WHERE {_UNSICHER}", (schwelle,)).fetchone()[0]  # noqa: S608
        if schwelle > wiki.sicherheit(wiki.TIEFE):   # sonst ist keine Zuordnung eines Wikis unsicher (spart den Gang durch alle)
            vorschlaege += v.execute("SELECT count(*) FROM wikiseite WHERE sicherheit > 0 AND sicherheit < ?", (schwelle,)).fetchone()[0]
        zuletzt = v.execute("SELECT wert FROM angaben WHERE schluessel='zuletzt'").fetchone()
        # direkt gezählt, nicht aus `zahl`: die gilt erst, wenn eine Fassung fertig ist, und der Stand soll auch während
        # des Ordnens stimmen
        ohne = v.execute("SELECT count(*) FROM zuordnung WHERE kategorie=?", (OHNE,)).fetchone()[0]
        ohne += v.execute("SELECT coalesce(sum(artikel), 0) FROM wikizahl WHERE kennung=?", (OHNE,)).fetchone()[0]
        return Katalogart(art=art, artikel=artikel, ohne=ohne, vorschlaege=vorschlaege, zuletzt=zuletzt[0] if zuletzt else "")


def _unter(v: sqlite3.Connection, ober: str, grenze: int | None = None) -> list[Unterkategorie]:
    sql = """SELECT k.kennung, k.name, z.artikel FROM kategorie k JOIN zahl z USING (kennung)
             WHERE k.ober=? AND z.artikel > 0 ORDER BY z.artikel DESC, k.name"""
    zeilen = v.execute(sql + (" LIMIT ?" if grenze else ""), (ober, grenze) if grenze else (ober,)).fetchall()
    return [Unterkategorie(kennung=z[0], name=z[1], artikel=z[2]) for z in zeilen]


def baum(ablage: Katalogablage, art: Art) -> Katalogbaum:
    with ablage.lesen(art) as v:
        if v is None:
            return Katalogbaum(art=art, ober=[])
        ober = []
        for k in v.execute("""SELECT k.kennung, k.name, k.symbol, z.artikel FROM kategorie k JOIN zahl z USING (kennung)
                              WHERE k.ober='' AND k.kennung != ? AND z.artikel > 0 ORDER BY k.rang""", (OHNE,)).fetchall():
            alle = v.execute("SELECT count(*) FROM kategorie k JOIN zahl z USING (kennung) WHERE k.ober=? AND z.artikel > 0",
                             (k[0],)).fetchone()[0]
            unter = _unter(v, k[0], UNTER_IN_UEBERSICHT)
            ober.append(Oberkategorie(kennung=k[0], name=k[1], symbol=k[2], artikel=k[3], unter=unter, weitere=alle - len(unter)))
        return Katalogbaum(art=art, ober=ober)


def _pfad(v: sqlite3.Connection, kennung: str) -> list[Pfadteil]:
    teile: list[Pfadteil] = []
    while kennung:
        z = v.execute("SELECT name, ober FROM kategorie WHERE kennung=?", (kennung,)).fetchone()
        if z is None:
            break
        teile.insert(0, Pfadteil(kennung=kennung, name=z[0]))
        kennung = z[1]
    return teile


def _eigene(v: sqlite3.Connection, ast: str, quelle: str, werte: list, buch: str, bis: int, schwelle: float) -> list[Katalogartikel]:
    """Die ersten `bis` Seiten der Bücher mit eigenem Index im Ast, je Seite die sicherste Zuordnung."""
    nur_buch = " AND z.buch = ?" if buch else ""
    # SQLite nimmt die übrigen Spalten aus der Zeile mit dem Höchstwert
    zeilen = v.execute(f"""{ast} SELECT z.buch, z.pfad, s.titel, z.etikett, z.kategorie, max(z.sicherheit), z.herkunft
                           {quelle.replace("FROM zuordnung z", "FROM zuordnung z JOIN seite s USING (buch, pfad)")}{nur_buch}
                           GROUP BY z.buch, z.pfad ORDER BY s.titel COLLATE NOCASE, z.buch LIMIT ?""",  # noqa: S608
                       [*werte, *([buch] if buch else []), bis]).fetchall()
    aus = [Katalogartikel(buch=z[0], pfad=z[1], titel=z[2], etikett=z[3], kategorie=z[4], sicherheit=z[5], herkunft=z[6],
                          vorschlag=z[5] < schwelle and z[6] not in ("offen", "nutzer")) for z in zeilen]
    return sorted(aus, key=lambda a: (ordnung(a.titel), a.buch))


def _namen(v: sqlite3.Connection, kennung: str) -> str:
    return " / ".join(p.name for p in _pfad(v, kennung))


def _aus_wiki(v: sqlite3.Connection, datei: Kategoriedatei, buchnr: int, buch: str, ast: str | None, artikel: int,
              seiten: int, bis: int, schwelle: float) -> list[Katalogartikel]:
    """Die ersten `bis` Seiten einer Fassung eines Wikis im Ast der Kategorie `ast` (None: alle unsicheren), in der
    Ordnung der Titel (die Nummern der Kategoriedatei folgen ihr)."""
    pfad = datei(buch)
    if pfad is None:
        return []
    if ast is None:
        cte, bedingung, werte = "", "w.sicherheit > 0 AND w.sicherheit < ?", [schwelle]
        dicht = True
    else:   # der Ast als Unterabfrage: große Äste haben mehr Kategorien, als SQLite Platzhalter erlaubt
        cte, bedingung, werte = _AST, "w.kat IN (SELECT nr FROM katnr WHERE kennung IN ast)", [ast]
        dicht = artikel >= DICHT * seiten
    # ein dichter Ast (viele Seiten des Buchs): in der Folge der Seiten gehen, bis genug da sind; ein dünner: seine
    # Kategorien lesen und sortieren (in der Folge der Seiten fänden sich seine wenigen erst nach langem Suchen)
    index = "INDEXED BY wikiseite_seite" if dicht else ""
    zeilen = v.execute(f"""{cte} SELECT w.seite, n.kennung, max(w.sicherheit) FROM wikiseite w {index} JOIN katnr n ON n.nr = w.kat
                           WHERE w.buch = ? AND {bedingung} GROUP BY w.seite ORDER BY w.seite LIMIT ?""",  # noqa: S608
                       [*werte, buchnr, bis]).fetchall()
    seiten = wiki.seiten_lesen(pfad, [z[0] for z in zeilen])
    namen: dict[str, str] = {}
    aus = []
    for seite, kennung, sicherheit in zeilen:
        if seite not in seiten:
            continue
        if kennung not in namen:
            namen[kennung] = _namen(v, kennung)
        aus.append(Katalogartikel(buch=buch, pfad=seiten[seite][0], titel=seiten[seite][1], etikett=namen[kennung],
                                  kategorie=kennung, sicherheit=sicherheit, herkunft="wiki" if sicherheit < 1 else "nutzer",
                                  vorschlag=0 < sicherheit < schwelle))
    return aus


def _gemischt(quellen: list[list[Katalogartikel]], ab: int, anzahl: int) -> list[Katalogartikel]:
    def schluessel(a: Katalogartikel) -> tuple[str, str]:
        return ordnung(a.titel), a.buch
    alle: Iterator[Katalogartikel] = heapq.merge(*quellen, key=schluessel)
    return list(itertools.islice(alle, ab, ab + anzahl))


def kategorie(ablage: Katalogablage, art: Art, kennung: str, schwelle: float, datei: Kategoriedatei, buch: str = "",
              ab: int = 0, anzahl: int = 50) -> Kategorieansicht:
    """Eine Kategorie mit dem ganzen Ast darunter; `VORSCHLAEGE` sammelt alle unsicheren Zuordnungen der Art."""
    with ablage.lesen(art) as v:
        if v is None:
            raise KeineKategorie(kennung)
        if kennung == VORSCHLAEGE:
            name, pfad, unter = "Vorschläge", [Pfadteil(kennung=VORSCHLAEGE, name="Vorschläge")], []
            quelle, werte = f"FROM zuordnung z WHERE {_UNSICHER}", [schwelle]
            cte, ast = "", None
        else:
            pfad = _pfad(v, kennung)
            if not pfad:
                raise KeineKategorie(kennung)
            name, unter = pfad[-1].name, _unter(v, kennung)
            cte, quelle, werte = _AST, "FROM zuordnung z WHERE z.kategorie IN ast", [kennung]
            ast = kennung
        zahlen = {z[0]: z[1] for z in v.execute(
            f"{cte} SELECT z.buch, count(DISTINCT z.pfad) {quelle} GROUP BY z.buch", werte)}  # noqa: S608
        wikis = [(z[0], z[1]) for z in v.execute("SELECT nr, buch FROM wikibuch")]
        for nr, b in wikis:
            if ast is None:
                n = v.execute("SELECT count(DISTINCT seite) FROM wikiseite WHERE buch=? AND sicherheit > 0 AND sicherheit < ?",
                              (nr, schwelle)).fetchone()[0] if schwelle > wiki.sicherheit(wiki.TIEFE) else 0
            else:
                z = v.execute("SELECT artikel FROM wikizahl WHERE buch=? AND kennung=?", (nr, kennung)).fetchone()
                n = z[0] if z else 0
            if n:
                zahlen[b] = n
        buecher = sorted((Buchzahl(buch=b, artikel=n) for b, n in zahlen.items()), key=lambda b: -b.artikel)
        gesamt = zahlen.get(buch, 0) if buch else sum(zahlen.values())
        bis = ab + anzahl
        quellen = [_eigene(v, cte, quelle, werte, buch, bis, schwelle)]
        seiten = dict(v.execute("SELECT buch, seiten FROM stand"))
        quellen += [_aus_wiki(v, datei, nr, b, ast, zahlen[b], seiten.get(b, 0), bis, schwelle) for nr, b in wikis
                    if zahlen.get(b) and (not buch or b == buch)]
        return Kategorieansicht(art=art, kennung=kennung, name=name, pfad=pfad, unter=unter, buecher=buecher, gesamt=gesamt,
                                artikel=_gemischt(quellen, ab, anzahl))


def wikifassung(ablage: Katalogablage, art: Art, buch: str) -> bool:
    """Ist die Fassung über ihre Kategoriedatei eingeordnet (ein Wiki)?"""
    with ablage.lesen(art) as v:
        return v is not None and v.execute("SELECT 1 FROM wikibuch WHERE buch=?", (buch,)).fetchone() is not None


def fassungen(ablage: Katalogablage, art: Art, buchname: str) -> list[str]:
    """Die Fassungen eines Buchs im Katalog der Art (Kennungen)."""
    with ablage.lesen(art) as v:
        return [] if v is None else [z[0] for z in v.execute("SELECT buch FROM stand WHERE buchname=?", (buchname,))]
