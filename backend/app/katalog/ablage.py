"""Ablage des Katalogs (HELF-541, docs/KATEGORIEN.md): eine SQLite-Datei je Art im Ordner `katalog` neben den eigenen
Indizes.

- `kategorie`: der Baum. Kennung des Grundgerüsts (etwa `natur`, `tiere`) oder, für gewachsene, `b:` mit dem gefalteten
  Etikett; `ober` leer für Oberkategorien; Herkunft `grundgeruest`, `buch` (aus Etiketten gewachsen), `ki` oder `nutzer`.
- `synonym`: gefaltete Namen und Synonyme, die auf eine Kategorie zeigen (Grundgerüst und gewachsene).
- `seite`: jede eingeordnete Seite einer Fassung mit Titel und Abdruck (aus dem eigenen Index).
- `zuordnung`: Seite in Kategorie, mit Sicherheit (0 bis 1), Herkunft und dem Etikett, das sie trägt.
- `entscheidung`: Bestätigt oder verworfen vom Nutzer, je Buch (Name ohne Datum) und Pfad: gilt über alle Fassungen.
- `stand`: je Fassung, wie weit die Einordnung ist (Nummer der letzten Seite, fertig), damit ein Abbruch dort fortsetzt;
  mit dem Zeitstempel des eigenen Index und dem Fingerabdruck von Grundgerüst und Einordnung (ändert sich einer, beginnt
  die Fassung von vorn).
- `zahl`: Artikel je Kategorie im ganzen Ast, jede Seite einmal; neu gezählt, wenn eine Fassung fertig ist.
- Wikis (Stufe 2, `wiki.py`) halten nur Nummern: `wikiseite` (Katalog-Kategorie aus `katnr`, Buch aus `wikibuch`, Nummer
  der Seite in der Kategoriedatei, Sicherheit) und `wikizahl` (Artikel je Kategorie und Buch im ganzen Ast).

Alle Schreibzugriffe laufen über eine Verbindung je Datei (`Katalogablage.datei`); Lesen öffnet eigene."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import get_args

from ..modell.buch import Art
from .zaehlen import zaehlen

FASSUNG = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS angaben (schluessel TEXT PRIMARY KEY, wert TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS kategorie (kennung TEXT PRIMARY KEY, ober TEXT NOT NULL, name TEXT NOT NULL, symbol TEXT NOT NULL,
                                      herkunft TEXT NOT NULL, rang INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS kategorie_ober ON kategorie (ober, rang);
CREATE TABLE IF NOT EXISTS synonym (gefaltet TEXT PRIMARY KEY, kategorie TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS seite (buch TEXT NOT NULL, pfad TEXT NOT NULL, titel TEXT NOT NULL, abdruck TEXT NOT NULL,
                                  PRIMARY KEY (buch, pfad)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS zuordnung (kategorie TEXT NOT NULL, buch TEXT NOT NULL, pfad TEXT NOT NULL, sicherheit REAL NOT NULL,
                                      herkunft TEXT NOT NULL, etikett TEXT NOT NULL,
                                      PRIMARY KEY (kategorie, buch, pfad)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS zuordnung_seite ON zuordnung (buch, pfad);
CREATE TABLE IF NOT EXISTS entscheidung (buchname TEXT NOT NULL, pfad TEXT NOT NULL, kategorie TEXT NOT NULL, urteil TEXT NOT NULL,
                                         zeit TEXT NOT NULL, PRIMARY KEY (buchname, pfad, kategorie)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS stand (buch TEXT PRIMARY KEY, buchname TEXT NOT NULL, index_stand TEXT NOT NULL, geruest TEXT NOT NULL,
                                  ab INTEGER NOT NULL, fertig INTEGER NOT NULL, seiten INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS stand_buchname ON stand (buchname);
CREATE TABLE IF NOT EXISTS zahl (kennung TEXT PRIMARY KEY, artikel INTEGER NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS katnr (nr INTEGER PRIMARY KEY, kennung TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS wikibuch (nr INTEGER PRIMARY KEY, buch TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS wikiseite (kat INTEGER NOT NULL, buch INTEGER NOT NULL, seite INTEGER NOT NULL, sicherheit REAL NOT NULL,
                                      PRIMARY KEY (kat, buch, seite)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS wikiseite_seite ON wikiseite (buch, seite, kat, sicherheit);
CREATE TABLE IF NOT EXISTS wikizahl (buch INTEGER NOT NULL, kennung TEXT NOT NULL, artikel INTEGER NOT NULL,
                                     PRIMARY KEY (buch, kennung)) WITHOUT ROWID;
"""

#: die Tabellen, die eine Datei der Ablage haben muss
TABELLEN = {"angaben", "kategorie", "synonym", "seite", "zuordnung", "entscheidung", "stand", "zahl", "katnr", "wikibuch",
            "wikiseite", "wikizahl"}


class Katalogablage:
    def __init__(self, ordner: Callable[[], str]) -> None:
        self._ordner = ordner
        self._vollstaendig: set[str] = set()       # Arten, deren Datei alle Tabellen hat (je Lauf einmal geprüft)

    def pfad(self, art: Art) -> Path | None:
        """Die Datei der Art; None ohne Ordner der eigenen Indizes."""
        ordner = self._ordner()
        return Path(ordner) / "katalog" / f"{art}.sqlite" if ordner else None

    @contextmanager
    def datei(self, art: Art) -> Iterator[sqlite3.Connection]:
        """Verbindung zum Schreiben: legt Ordner und Tabellen an, wenn nötig."""
        pfad = self.pfad(art)
        if pfad is None:
            raise FileNotFoundError("Kein Ordner für die eigenen Indizes eingestellt")
        pfad.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(pfad, timeout=30)) as v:
            v.execute("PRAGMA journal_mode=WAL")
            v.executescript(SCHEMA)
            v.row_factory = sqlite3.Row
            yield v

    def _tabellen_da(self, pfad: Path) -> bool:
        with closing(sqlite3.connect(f"file:{pfad}?mode=ro", uri=True, timeout=30)) as v:
            da = {z[0] for z in v.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return TABELLEN <= da

    @contextmanager
    def lesen(self, art: Art) -> Iterator[sqlite3.Connection | None]:
        """Verbindung nur zum Lesen; None, wenn es die Datei noch nicht gibt. Fehlen ihr Tabellen (eine Datei aus einer
        älteren Fassung, oder eine, die ein Job gerade erst anlegt), legt sie einmal die schreibende Verbindung an;
        sonst scheiterte jede Abfrage an ihnen (und mit ihr die Prüfung aller fälligen Fassungen)."""
        pfad = self.pfad(art)
        if pfad is None or not pfad.exists():
            yield None
            return
        if art not in self._vollstaendig:
            if not self._tabellen_da(pfad):
                with self.datei(art):
                    pass
            self._vollstaendig.add(art)
        with closing(sqlite3.connect(f"file:{pfad}?mode=ro", uri=True, timeout=30)) as v:
            v.row_factory = sqlite3.Row
            yield v

    def ueberall_entfernen(self, buch: str) -> None:
        """Eine Fassung aus den Katalogen aller Arten nehmen (die Art eines gelöschten Buchs ist nicht mehr zu lesen)."""
        for art in get_args(Art):
            self.fassung_entfernen(art, buch)

    def fassung_entfernen(self, art: Art, buch: str) -> None:
        """Eine Fassung geht (gelöscht oder ersetzt): ihre Seiten, Zuordnungen und ihr Stand gehen mit. Entscheidungen
        des Nutzers bleiben, sie gelten für das Buch."""
        pfad = self.pfad(art)
        if pfad is None or not pfad.exists():
            return
        with self.datei(art) as v:
            for tabelle in ("seite", "zuordnung", "stand"):
                v.execute(f"DELETE FROM {tabelle} WHERE buch=?", (buch,))  # noqa: S608 - feste Namen
            if nr := v.execute("SELECT nr FROM wikibuch WHERE buch=?", (buch,)).fetchone():
                for tabelle in ("wikiseite", "wikizahl"):
                    v.execute(f"DELETE FROM {tabelle} WHERE buch=?", (nr[0],))  # noqa: S608 - feste Namen
                v.execute("DELETE FROM wikibuch WHERE nr=?", (nr[0],))
            zaehlen(v)
            v.commit()
