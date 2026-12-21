"""Etiketten aus dem eigenen Index einer Fassung (HELF-541): was ein Buch an einer Seite mitbringt. Ein Etikett ist ein
Pfad vom Allgemeinen zum Besonderen (Rubrik "Image/ImageMagick" ist `("Image", "ImageMagick")`, ein Schlagwort ist ein
Pfad aus einem Teil). Je Art eine Regel, woher sie kommen:

- Frage und Antwort: die Schlagwörter der Frage (jedes ein Etikett)
- Anleitung: der Geräteast (Gerät, Kategorie bis unter die Startseite), vom größten zum kleinsten; eine Geräteseite
  selbst steht unter den Geräteseiten darüber (aus dem Baum der Unterkategorien)
- alle übrigen: die Rubrik der Seite (Brotkrume, Pfad), zerlegt an "/", " · " und " > "

Gelesen wird seitenweise ab einer Nummer, damit ein Job in Stücken arbeitet und nach Abbruch fortsetzt."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from ..modell.buch import Art

Etikett = tuple[str, ...]

_TRENNER = re.compile(r"\s*(?:/|·|›|>)\s*")
#: Rubriken, die nichts über das Thema sagen (die Art der Seite selbst)
_LEER = {"", "fragen", "questions", "startseite", "home"}
#: so tief steigt ein Geräteast höchstens (Schutz gegen Kreise im Baum)
TIEFE = 20


@dataclass
class Seite:
    nr: int
    pfad: str
    titel: str
    abdruck: str
    etiketten: list[Etikett] = field(default_factory=list)


def _rubrik(rubrik: str) -> list[Etikett]:
    teile = tuple(t for t in _TRENNER.split(rubrik.strip()) if t and t.casefold() not in _LEER)
    return [teile] if teile else []


def _oeffnen(pfad: Path) -> sqlite3.Connection:
    v = sqlite3.connect(f"file:{pfad}?mode=ro", uri=True, timeout=30)
    v.row_factory = sqlite3.Row
    return v


def anzahl(pfad: Path) -> int:
    """Seiten im eigenen Index (für den Fortschritt)."""
    with closing(_oeffnen(pfad)) as v:
        return int(v.execute("SELECT count(*) FROM seiten").fetchone()[0])


def _geraeteaeste(v: sqlite3.Connection, nummern: list[int]) -> dict[int, Etikett]:
    """Je Anleitung ihr Geräteast: die Geräteseiten darüber (ohne Startseite), geordnet vom größten zum kleinsten (das
    größte umfasst die meisten Anleitungen)."""
    if not nummern:
        return {}
    marken = ",".join("?" * len(nummern))
    zeilen = v.execute(f"""SELECT e.nr, e.oben, coalesce(s.titel, e.oben) AS titel, g.n
                           FROM register_einordnung e
                           JOIN (SELECT oben, count(*) AS n FROM register_einordnung GROUP BY oben) g ON g.oben = e.oben
                           LEFT JOIN seiten s ON s.pfad = e.oben
                           WHERE e.nr IN ({marken})""", nummern).fetchall()  # noqa: S608 - nur Platzhalter
    je: dict[int, list[tuple[int, str]]] = {}
    for z in zeilen:
        if z["oben"].casefold().startswith("home/") or z["titel"].casefold() in _LEER:
            continue
        je.setdefault(z["nr"], []).append((z["n"], z["titel"]))
    return {nr: tuple(t for _n, t in sorted(teile, key=lambda x: -x[0])) for nr, teile in je.items()}


@lru_cache(maxsize=4)
def _eltern(pfad: Path, _stand: int) -> dict[str, tuple[str, str]]:
    """Je Geräteseite (Pfad) die Seite darüber mit Pfad und Titel; einmal je Datei und Stand gelesen."""
    with closing(_oeffnen(pfad)) as v:
        return {z["kind"]: (z["pfad"], z["titel"]) for z in v.execute(
            "SELECT g.kind, s.pfad, s.titel FROM geraet_kind g JOIN seiten s ON s.nr = g.nr")}


def _geraeteast(eltern: dict[str, tuple[str, str]], pfad: str) -> Etikett:
    """Die Geräteseiten über einer Geräteseite, von oben nach unten, ohne Startseite."""
    ast: list[str] = []
    besucht = {pfad}
    while (oben := eltern.get(pfad)) and len(ast) < TIEFE and oben[0] not in besucht:
        pfad, titel = oben
        besucht.add(pfad)
        if not pfad.casefold().startswith("home/") and titel.casefold() not in _LEER:
            ast.append(titel)
    return tuple(reversed(ast))


def seiten(pfad: Path, art: Art, ab: int, stueck: int) -> list[Seite]:
    """Bis zu `stueck` Seiten mit Nummer über `ab`, in der Folge der Nummern, mit ihren Etiketten."""
    with closing(_oeffnen(pfad)) as v:
        zeilen = v.execute("SELECT nr, pfad, titel, rubrik, abdruck FROM seiten WHERE nr > ? ORDER BY nr LIMIT ?",
                           (ab, stueck)).fetchall()
        aus = [Seite(z["nr"], z["pfad"], z["titel"], z["abdruck"] or "") for z in zeilen]
        nummern = [s.nr for s in aus]
        if art == "frage_antwort" and nummern:
            marken = ",".join("?" * len(nummern))
            woerter: dict[int, list[Etikett]] = {}
            for z in v.execute(f"SELECT nr, wort FROM schlagwoerter WHERE nr IN ({marken})", nummern):  # noqa: S608
                woerter.setdefault(z["nr"], []).append((z["wort"],))
            for s in aus:
                s.etiketten = woerter.get(s.nr, [])
        elif art == "anleitung":
            aeste = _geraeteaeste(v, nummern)
            eltern = _eltern(pfad, pfad.stat().st_mtime_ns)
            for s, z in zip(aus, zeilen, strict=True):
                ast = aeste.get(s.nr) or (_geraeteast(eltern, s.pfad) if s.pfad in eltern else ())
                s.etiketten = [ast] if ast else _rubrik(z["rubrik"] or "")
        else:
            for s, z in zip(aus, zeilen, strict=True):
                s.etiketten = _rubrik(z["rubrik"] or "")
    return aus


def alle(pfad: Path, art: Art, stueck: int = 2000) -> Iterator[Seite]:
    """Alle Seiten, stückweise gelesen (für Tests und kleine Bücher)."""
    ab = 0
    while teil := seiten(pfad, art, ab, stueck):
        yield from teil
        ab = teil[-1].nr
