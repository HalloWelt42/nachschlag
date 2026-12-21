"""Lesen aus dem Katalog (HELF-541) für die Seite Kategorien. Die Zahl der Artikel je Kategorie (ganzer Ast, jede Seite
einmal) steht vorberechnet in `zahl` (ordnen.zaehlen); Listen und Filter je Buch fragen den Ast hier ab. Was unter der
Schwelle liegt und nicht vom Nutzer entschieden ist, ist ein Vorschlag."""

from __future__ import annotations

import sqlite3

from ..modell.buch import Art
from .ablage import Katalogablage
from .modelle import Buchzahl, Kategorieansicht, Katalogart, Katalogartikel, Katalogbaum, Oberkategorie, Pfadteil, Unterkategorie
from .ordnen import OHNE

#: die Sicht aller Vorschläge einer Art (keine Kategorie des Baums)
VORSCHLAEGE = "vorschlaege"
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
        artikel = v.execute("SELECT count(*) FROM seite").fetchone()[0]
        if not artikel:
            return None
        vorschlaege = v.execute(f"SELECT count(*) FROM zuordnung z WHERE {_UNSICHER}", (schwelle,)).fetchone()[0]  # noqa: S608
        zuletzt = v.execute("SELECT wert FROM angaben WHERE schluessel='zuletzt'").fetchone()
        # direkt gezählt, nicht aus `zahl`: die gilt erst, wenn eine Fassung fertig ist, und der Stand soll auch während
        # des Ordnens stimmen
        ohne = v.execute("SELECT count(*) FROM zuordnung WHERE kategorie=?", (OHNE,)).fetchone()[0]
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


def kategorie(ablage: Katalogablage, art: Art, kennung: str, schwelle: float, buch: str = "", ab: int = 0,
              anzahl: int = 50) -> Kategorieansicht:
    """Eine Kategorie mit dem ganzen Ast darunter; `VORSCHLAEGE` sammelt alle unsicheren Zuordnungen der Art."""
    with ablage.lesen(art) as v:
        if v is None:
            raise KeineKategorie(kennung)
        nur_buch = " AND z.buch = ?" if buch else ""
        if kennung == VORSCHLAEGE:
            name, pfad, unter = "Vorschläge", [Pfadteil(kennung=VORSCHLAEGE, name="Vorschläge")], []
            quelle, werte = f"FROM zuordnung z WHERE {_UNSICHER}", [schwelle]
            ast = ""
        else:
            pfad = _pfad(v, kennung)
            if not pfad:
                raise KeineKategorie(kennung)
            name, unter = pfad[-1].name, _unter(v, kennung)
            ast, quelle, werte = _AST, "FROM zuordnung z WHERE z.kategorie IN ast", [kennung]
        buecher = [Buchzahl(buch=z[0], artikel=z[1]) for z in v.execute(
            f"{ast} SELECT z.buch, count(DISTINCT z.pfad) {quelle} GROUP BY z.buch ORDER BY 2 DESC", werte)]  # noqa: S608
        gesamt = next((b.artikel for b in buecher if b.buch == buch), 0) if buch else sum(b.artikel for b in buecher)
        # je Seite die sicherste Zuordnung im Ast (SQLite nimmt die übrigen Spalten aus der Zeile mit dem Höchstwert)
        zeilen = v.execute(f"""{ast} SELECT z.buch, z.pfad, s.titel, z.etikett, z.kategorie, max(z.sicherheit), z.herkunft
                               {quelle}{nur_buch} GROUP BY z.buch, z.pfad
                               ORDER BY s.titel COLLATE NOCASE, z.buch LIMIT ? OFFSET ?""".replace(
                                   "FROM zuordnung z", "FROM zuordnung z JOIN seite s USING (buch, pfad)"),  # noqa: S608
                           [*werte, *([buch] if buch else []), anzahl, ab]).fetchall()
        artikel = [Katalogartikel(buch=z[0], pfad=z[1], titel=z[2], etikett=z[3], kategorie=z[4], sicherheit=z[5], herkunft=z[6],
                                  vorschlag=z[5] < schwelle and z[6] not in ("offen", "nutzer"))
                   for z in zeilen]
        return Kategorieansicht(art=art, kennung=kennung, name=name, pfad=pfad, unter=unter, buecher=buecher, gesamt=gesamt,
                                artikel=artikel)


def fassungen(ablage: Katalogablage, art: Art, buchname: str) -> list[str]:
    """Die Fassungen eines Buchs im Katalog der Art (Kennungen)."""
    with ablage.lesen(art) as v:
        return [] if v is None else [z[0] for z in v.execute("SELECT buch FROM stand WHERE buchname=?", (buchname,))]
