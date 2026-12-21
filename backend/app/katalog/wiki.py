"""Stufe 2 (HELF-541, docs/KATEGORIEN.md): die Wikis von Wikimedia kommen über ihre Kategoriedateien (WIKI-75) in den
Katalog ihrer Art.

Gesucht wird vom Grundgerüst abwärts: Startpunkte sind die Wiki-Kategorien, deren gefalteter Titel ein Name oder Synonym
des Grundgerüsts ist. Von dort geht es über die Unterkategorien bis zur Tiefe `TIEFE`; jede Wiki-Kategorie gehört zu den
Zielen, die sie auf dem kürzesten Weg erreicht. Unter einem Ziel wächst die erste echte Themenkategorie des Wegs als
Unterkategorie (Herkunft `wiki`); Gliederungen ("Film nach Genre", "Liste (Physik)", Kategorien ohne eigene Seiten)
werden übersprungen. Eine Seite steht in den Zielen ihrer nächstgelegenen Kategorien: Länder- und Ortskategorien enthalten
alles über das Land, wer über sie weit weg landet, gehört nicht dorthin (gemessen an der deutschen Wikipedia: ohne diese
Regel stand die Hälfte aller Seiten unter Staaten). Je Schritt Weg sinkt die Sicherheit um `JE_SCHRITT`.

Sparsam: der Katalog kopiert keine Seiten. Er hält je Seite nur Nummern (Katalog-Kategorie, Buch, Seite der
Kategoriedatei) und die Sicherheit in `wikiseite`, dazu die Zahl der Artikel je Kategorie und Buch in `wikizahl`; Titel
und Pfad liest die Seite Kategorien beim Anzeigen aus der Kategoriedatei. Eine Fassung ordnet sich in einem Schritt ein
(Minuten, nicht Stunden) und wird erst am Ende geschrieben: abgebrochen bleibt der alte Stand."""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from ..kategorien import schema as kategorienschema
from .faltung import falten
from .ordnen import OHNE, SICHER

#: so weit geht die Suche vom Grundgerüst abwärts (gemessen: Tiefe 5 ordnet 87 % der deutschen Wikipedia ein)
TIEFE = 5
#: so viel weniger sicher je Schritt vom Grundgerüst weg (Tiefe 5: 0,75, über der Vorgabe der Schwelle)
JE_SCHRITT = 0.05
#: Fassung der Regeln dieser Datei: höher zählen, wenn sich die Einordnung ändert; alle Wikis ordnen sich dann neu
REGELN = 1
#: so oft (in Seiten) meldet die Einordnung den Fortschritt (und kann dabei abgebrochen werden)
TAKT = 100_000
#: so viele Zeilen schreibt die Ablage auf einmal
STAPEL = 50_000
_EINFUEGEN = "INSERT OR REPLACE INTO wikiseite (kat, buch, seite, sicherheit) VALUES (?,?,?,?)"


def sicherheit(tiefe: int) -> float:
    return round(SICHER - JE_SCHRITT * tiefe, 2)


def projekt(titel: str) -> bool:
    """Eine Kategorie, die nichts über ihre Seiten sagt: über das Wiki selbst (Bewertungen, Wartung) oder nur über einen
    Namen ("Pflanze als Namensgeber für einen Asteroiden" enthält Asteroiden, keine Pflanzen)."""
    return titel.startswith(("Wikipedia:", "Wikipedia_", "Wikibooks:", "Wikivoyage:")) or "_als_Namensgeber" in titel \
        or "_named_after_" in titel


def gliederung(titel: str, seiten: int) -> bool:
    """Eine Kategorie, die nur gliedert: wächst nicht als Unterkategorie, ihre Kinder dürfen es."""
    t = titel.casefold()
    return seiten == 0 or "_nach_" in t or "_by_" in t or t.startswith(("liste_", "list_of_", "lists_of_"))


@dataclass(frozen=True)
class Ergebnis:
    seiten: int
    ohne: int


class Wegsuche:
    """Die Kategorien des Wikis mit ihren Zielen im Katalog: je Wiki-Kategorie (Tiefe, {(Ziel, Ast)}); der Ast ist die
    Nummer der ersten Themenkategorie unter dem Startpunkt (0: noch keine, die Seite steht im Ziel selbst)."""

    def __init__(self, k: sqlite3.Connection, synonyme: dict[str, str]) -> None:
        self._k = k
        self._titel: dict[int, str] = {}
        seiten: dict[int, int] = {}
        start: dict[int, set[tuple[str, int]]] = defaultdict(set)
        for nr, titel, n in k.execute("SELECT nr, titel, seiten FROM kategorie"):
            seiten[nr] = n
            if ziel := synonyme.get(falten(kategorienschema.anzeigen(titel))):
                start[nr].add((ziel, 0))
        kinder: dict[int, list[int]] = defaultdict(list)
        for ober, unter in k.execute("SELECT ober, unter FROM unterkategorie"):
            kinder[ober].append(unter)
        self.ziel: dict[int, tuple[int, frozenset[tuple[str, int]]]] = {n: (0, frozenset(z)) for n, z in start.items()}
        front = list(start)
        for tiefe in range(1, TIEFE + 1):
            neu: dict[int, set[tuple[str, int]]] = defaultdict(set)
            for n in front:
                for u in kinder.get(n, ()):
                    if (u in self.ziel and self.ziel[u][0] < tiefe) or projekt(self.titel(u)):
                        continue
                    for ziel, ast in self.ziel[n][1]:
                        neu[u].add((ziel, ast or (0 if gliederung(self.titel(u), seiten.get(u, 0)) else u)))
            for u, z in neu.items():
                self.ziel[u] = (tiefe, frozenset(z))
            front = list(neu)

    def titel(self, nr: int) -> str:
        if (t := self._titel.get(nr)) is None:
            t = self._titel[nr] = self._k.execute("SELECT titel FROM kategorie WHERE nr=?", (nr,)).fetchone()[0]
        return t

    def naechste(self, kategorien: list[int]) -> tuple[int, set[tuple[str, int]]] | None:
        """Die Ziele der nächstgelegenen Kategorien einer Seite mit ihrer Tiefe; keine erreichbar: None."""
        naechste: int | None = None
        ziele: set[tuple[str, int]] = set()
        for kat in kategorien:
            if (z := self.ziel.get(kat)) is None:
                continue
            if naechste is None or z[0] < naechste:
                naechste, ziele = z[0], set(z[1])
            elif z[0] == naechste:
                ziele |= z[1]
        return None if naechste is None else (naechste, ziele)


def _seiten(k: sqlite3.Connection) -> Iterator[tuple[int, list[int]]]:
    """Jede Seite der Kategoriedatei mit ihren Kategorien (leer: keine sichtbare), in der Folge der Nummern."""
    zugeordnet = k.execute("SELECT seite, kategorie FROM seite_kategorie ORDER BY seite")
    z = zugeordnet.fetchone()
    for (nr,) in k.execute("SELECT nr FROM seite ORDER BY nr"):
        liste: list[int] = []
        while z is not None and z[0] <= nr:
            if z[0] == nr:
                liste.append(z[1])
            z = zugeordnet.fetchone()
        yield nr, liste


def _vorfahren(ober: dict[str, str], kennung: str) -> set[str]:
    aus: set[str] = set()
    while kennung and kennung not in aus:
        aus.add(kennung)
        kennung = ober.get(kennung, "")
    return aus


class Wikieinordnung:
    """Ordnet eine Fassung eines Wikis in die Ablage der Art (Verbindung `v`, schreibend) ein."""

    def __init__(self, v: sqlite3.Connection, buch: str, buchname: str) -> None:
        self._v, self._buchname = v, buchname
        self._ober = dict(v.execute("SELECT kennung, ober FROM kategorie"))
        self._nummern = dict(v.execute("SELECT kennung, nr FROM katnr"))
        self.buchnr = buchnummer(v, buch)
        # je Ziel und Ast einmal berechnet: die Kennung im Katalog und alle Kategorien darüber
        self._kennung: dict[tuple[str, int], str] = {}
        self._darueber: dict[str, frozenset[str]] = {}

    def _nr(self, kennung: str) -> int:
        if (nr := self._nummern.get(kennung)) is None:
            nr = self._nummern[kennung] = katnummer(self._v, kennung)
        return nr

    def _ziel(self, weg: Wegsuche, ziel: str, ast: int) -> str:
        if (kennung := self._kennung.get((ziel, ast))) is None:
            kennung = self._kennung[(ziel, ast)] = self._gewachsen(ziel, weg.titel(ast)) if ast else ziel
        return kennung

    def _vorfahren(self, kennung: str) -> frozenset[str]:
        if (aus := self._darueber.get(kennung)) is None:
            aus = self._darueber[kennung] = frozenset(_vorfahren(self._ober, kennung))
        return aus

    def _gewachsen(self, ziel: str, titel: str) -> str:
        name = kategorienschema.anzeigen(titel)
        kennung = f"{ziel}/{falten(name)}"
        if kennung not in self._ober:
            self._v.execute("INSERT OR IGNORE INTO kategorie (kennung, ober, name, symbol, herkunft, rang) VALUES (?,?,?, '', 'wiki', 0)",
                            (kennung, ziel, name))
            self._ober[kennung] = ziel
        return kennung

    def _urteile(self, k: sqlite3.Connection) -> dict[tuple[int, str], str]:
        """Urteile des Nutzers über Seiten dieses Buchs, nach Nummer der Seite in dieser Fassung."""
        aus = {}
        for pfad, kategorie, urteil in self._v.execute("SELECT pfad, kategorie, urteil FROM entscheidung WHERE buchname=?",
                                                       (self._buchname,)).fetchall():
            if z := k.execute("SELECT nr FROM seite WHERE pfad=?", (pfad,)).fetchone():
                aus[(z[0], kategorie)] = urteil
        return aus

    def einordnen(self, datei: Path, synonyme: dict[str, str], melden: Callable[[int, int], None]) -> Ergebnis:
        """`melden(erledigt, gesamt)` darf werfen, um abzubrechen; geschrieben ist dann nichts (die Verbindung hält
        alles bis zum Commit des Aufrufers)."""
        v = self._v
        with closing(kategorienschema.lesen(datei)) as k:
            k.row_factory = None
            weg = Wegsuche(k, synonyme)
            urteile = self._urteile(k)
            gesamt = k.execute("SELECT count(*) FROM seite").fetchone()[0]
            melden(0, gesamt)
            v.execute("DELETE FROM wikiseite WHERE buch=?", (self.buchnr,))
            v.execute("DELETE FROM wikizahl WHERE buch=?", (self.buchnr,))
            zahl: Counter[str] = Counter()
            stapel: list[tuple[int, int, int, float]] = []
            ohne = 0
            for i, (seite, kategorien) in enumerate(_seiten(k), 1):
                if i % TAKT == 0:
                    melden(i, gesamt)
                zeilen: dict[str, float] = {}
                if gefunden := weg.naechste(kategorien):
                    tiefe, ziele = gefunden
                    for ziel, ast in ziele:
                        kennung = self._ziel(weg, ziel, ast)
                        urteil = urteile.get((seite, kennung))
                        if urteil != "nein":
                            zeilen[kennung] = SICHER if urteil == "ja" else sicherheit(tiefe)
                if not zeilen:
                    zeilen[OHNE] = 0.0
                    ohne += 1
                vorfahren: set[str] = set()
                for kennung, s in zeilen.items():
                    stapel.append((self._nr(kennung), self.buchnr, seite, s))
                    vorfahren |= self._vorfahren(kennung)
                zahl.update(vorfahren)
                if len(stapel) >= STAPEL:
                    v.executemany(_EINFUEGEN, stapel)
                    stapel.clear()
            v.executemany(_EINFUEGEN, stapel)
            v.executemany("INSERT INTO wikizahl (buch, kennung, artikel) VALUES (?,?,?)",
                          [(self.buchnr, kennung, n) for kennung, n in zahl.items()])
            melden(gesamt, gesamt)
            return Ergebnis(seiten=gesamt, ohne=ohne)


def buchnummer(v: sqlite3.Connection, buch: str) -> int:
    v.execute("INSERT OR IGNORE INTO wikibuch (buch) VALUES (?)", (buch,))
    return v.execute("SELECT nr FROM wikibuch WHERE buch=?", (buch,)).fetchone()[0]


def katnummer(v: sqlite3.Connection, kennung: str) -> int:
    v.execute("INSERT OR IGNORE INTO katnr (kennung) VALUES (?)", (kennung,))
    return v.execute("SELECT nr FROM katnr WHERE kennung=?", (kennung,)).fetchone()[0]


def synonyme(v: sqlite3.Connection) -> dict[str, str]:
    """Gefaltete Namen und Synonyme des Grundgerüsts (Startpunkte sind nur feste Kategorien, nicht Gewachsenes)."""
    return dict(v.execute("""SELECT s.gefaltet, s.kategorie FROM synonym s JOIN kategorie k ON k.kennung = s.kategorie
                             WHERE k.herkunft = 'grundgeruest' AND k.kennung != ?""", (OHNE,)))


def seiten_lesen(datei: Path, nummern: list[int]) -> dict[int, tuple[str, str]]:
    """Pfad und Titel (wie das Wiki ihn zeigt) der Seiten mit diesen Nummern."""
    if not nummern:
        return {}
    with closing(kategorienschema.lesen(datei)) as k:
        marken = ",".join("?" * len(nummern))
        return {z[0]: (z[1], kategorienschema.anzeigen(z[2])) for z in
                k.execute(f"SELECT nr, pfad, titel FROM seite WHERE nr IN ({marken})", nummern)}  # noqa: S608


def seitennummer(datei: Path, pfad: str) -> int | None:
    with closing(kategorienschema.lesen(datei)) as k:
        z = k.execute("SELECT nr FROM seite WHERE pfad=?", (pfad,)).fetchone()
        return z[0] if z else None


def entscheiden(v: sqlite3.Connection, buch: str, seite: int, kennung: str, urteil: str) -> None:
    """Ein Urteil des Nutzers sofort auf eine Fassung eines Wikis anwenden (gespeichert ist es schon, für das Buch);
    verworfen zählen die Kategorien, in denen die Seite danach nicht mehr steht, eins weniger."""
    b = v.execute("SELECT nr FROM wikibuch WHERE buch=?", (buch,)).fetchone()
    k = v.execute("SELECT nr FROM katnr WHERE kennung=?", (kennung,)).fetchone()
    if b is None or k is None:
        return
    if urteil == "ja":
        v.execute("UPDATE wikiseite SET sicherheit=? WHERE kat=? AND buch=? AND seite=?", (SICHER, k[0], b[0], seite))
        return
    ober = dict(v.execute("SELECT kennung, ober FROM kategorie"))

    def ast() -> set[str]:
        aus: set[str] = set()
        for (kat,) in v.execute("SELECT n.kennung FROM wikiseite w JOIN katnr n ON n.nr = w.kat WHERE w.buch=? AND w.seite=?",
                                (b[0], seite)):
            aus |= _vorfahren(ober, kat)
        return aus

    vorher = ast()
    if not v.execute("DELETE FROM wikiseite WHERE kat=? AND buch=? AND seite=?", (k[0], b[0], seite)).rowcount:
        return
    nachher = ast()
    if not nachher:
        # war es die einzige Kategorie, steht die Seite nun ohne Einordnung (die KI-Stufe nimmt sie dort auf)
        v.execute(_EINFUEGEN, (katnummer(v, OHNE), b[0], seite, 0.0))
        nachher = {OHNE}
    for kat in vorher - nachher:
        v.execute("UPDATE wikizahl SET artikel = artikel - 1 WHERE buch=? AND kennung=?", (b[0], kat))
    for kat in nachher - vorher:
        v.execute("""INSERT INTO wikizahl (buch, kennung, artikel) VALUES (?,?,1)
                     ON CONFLICT(buch, kennung) DO UPDATE SET artikel = artikel + 1""", (b[0], kat))
