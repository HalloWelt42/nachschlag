"""Einordnen (HELF-541, docs/KATEGORIEN.md): Etiketten einer Seite auf Kategorien des Katalogs ihrer Art.

Ein Etikett ist ein Pfad vom Allgemeinen zum Besonderen. Gesucht wird vom Besonderen her der erste Teil, dessen gefaltete
Schreibweise ein Name oder Synonym einer Kategorie ist; sicher (1,0), wenn es der besonderste Teil ist, sonst 0,9. Trifft
kein ganzer Teil, darf ein Synonym als Wortfolge in einem Teil stehen ("Grundlegendes JavaScript" bei JavaScript): das
ist nur ein Vorschlag (0,6, unter der Schwelle). Die Teile danach wachsen als Unterkategorien darunter (Herkunft `buch`),
die Seite steht in der besondersten; gleiche aufeinanderfolgende Teile (eine Geräteseite und ihre Familie heißen oft
gleich) zählen einmal. Findet sich nichts, bleibt das Etikett offen (die lokale KI ordnet es später ein); eine Seite
ohne eingeordnetes Etikett steht in "Ohne Einordnung".

Entscheidungen des Nutzers gelten für das Buch über alle Fassungen: verworfen fällt weg, bestätigt gilt als sicher."""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

from ..modell.buch import Art
from .etiketten import Etikett, Seite
from .faltung import falten
from .grundgeruest import Vorgabe, grundgeruest

SICHER = 1.0
#: ein allgemeinerer Teil des Etiketts traf: die Seite steht darunter, etwas weniger sicher
ALLGEMEINER = 0.9
#: ein Synonym steht als Wortfolge in einem Teil: nur ein Vorschlag
ENTHALTEN = 0.6
#: so viele Wörter hat ein Synonym höchstens, das als Wortfolge gesucht wird
WORTFOLGE = 4
OHNE = "ohne"
#: Fassung der Regeln dieser Datei: höher zählen, wenn sich die Einordnung ändert; alle Fassungen ordnen sich dann neu
REGELN = 1


def fingerabdruck(art: Art) -> str:
    """Grundgerüst der Art und Fassung der Regeln in einem Wert: ändert sich einer, ist eine Fassung neu einzuordnen."""
    return hashlib.sha256(f"{REGELN}:{grundgeruest(art).model_dump_json()}".encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Treffer:
    kategorie: str
    sicherheit: float
    herkunft: str
    etikett: str


def grundgeruest_einspielen(v: sqlite3.Connection, art: Art) -> None:
    """Das Grundgerüst der Art in die Ablage: Kategorien und Synonyme (geänderte Namen gelten sofort, Gewachsenes bleibt)."""
    def einspielen(k: Vorgabe, ober: str, rang: int) -> None:
        v.execute("""INSERT INTO kategorie (kennung, ober, name, symbol, herkunft, rang) VALUES (?,?,?,?, 'grundgeruest', ?)
                     ON CONFLICT(kennung) DO UPDATE SET ober=excluded.ober, name=excluded.name, symbol=excluded.symbol,
                     herkunft='grundgeruest', rang=excluded.rang""", (k.kennung, ober, k.name, k.symbol, rang))
        for wort in [k.name, *k.synonyme]:
            if gefaltet := falten(wort):
                v.execute("INSERT OR REPLACE INTO synonym (gefaltet, kategorie) VALUES (?,?)", (gefaltet, k.kennung))
        for i, u in enumerate(k.unter):
            einspielen(u, k.kennung, i)

    for i, k in enumerate(grundgeruest(art).kategorie):
        einspielen(k, "", i)
    v.execute("""INSERT INTO kategorie (kennung, ober, name, symbol, herkunft, rang)
                 VALUES (?, '', 'Ohne Einordnung', 'fa-circle-question', 'grundgeruest', 1000000)
                 ON CONFLICT(kennung) DO NOTHING""", (OHNE,))


class Einordner:
    """Ordnet die Seiten einer Fassung ein; hält Synonyme und Gewachsenes im Speicher, schreibt in die Ablage."""

    def __init__(self, v: sqlite3.Connection, buchname: str) -> None:
        self._v, self._buchname = v, buchname
        self._synonyme = dict(v.execute("SELECT gefaltet, kategorie FROM synonym"))
        self._bekannt = {k for (k,) in v.execute("SELECT kennung FROM kategorie")}
        self._entscheidung = {(z[0], z[1]): z[2] for z in v.execute(
            "SELECT pfad, kategorie, urteil FROM entscheidung WHERE buchname=?", (buchname,))}

    def _wachsen(self, ober: str, teil: str) -> str:
        """Die Unterkategorie `teil` unter `ober`; neu angelegt, wenn es sie noch nicht gibt."""
        kennung = f"{ober}/{falten(teil)}"
        if kennung not in self._bekannt:
            self._v.execute("INSERT OR IGNORE INTO kategorie (kennung, ober, name, symbol, herkunft, rang) VALUES (?,?,?, '', 'buch', 0)",
                            (kennung, ober, teil.strip()))
            self._bekannt.add(kennung)
        return kennung

    def _enthalten(self, gefaltet: str) -> str | None:
        """Ein Synonym als Wortfolge im Teil, die längste zuerst."""
        woerter = gefaltet.split(" ")
        for n in range(min(WORTFOLGE, len(woerter) - 1), 0, -1):
            for i in range(len(woerter) - n + 1):
                folge = " ".join(woerter[i:i + n])
                if len(folge) >= 4 and (kategorie := self._synonyme.get(folge)):
                    return kategorie
        return None

    def treffer(self, etikett: Etikett) -> Treffer | None:
        """Die Kategorie eines Etiketts; None, wenn keiner seiner Teile einen Namen oder ein Synonym trifft."""
        teile: list[tuple[str, str]] = []
        for t in etikett:
            if (g := falten(t)) and (not teile or teile[-1][1] != g):
                teile.append((t, g))
        anzeige = " / ".join(t for t, _g in teile)
        for weise in ("ganz", "enthalten"):
            for i in range(len(teile) - 1, -1, -1):
                kategorie = self._synonyme.get(teile[i][1]) if weise == "ganz" else self._enthalten(teile[i][1])
                if kategorie is None:
                    continue
                for teil, _g in teile[i + 1:]:
                    kategorie = self._wachsen(kategorie, teil)
                sicherheit = ENTHALTEN if weise == "enthalten" else SICHER if i == len(teile) - 1 else ALLGEMEINER
                return Treffer(kategorie, sicherheit, "buch", anzeige)
        return None

    def einordnen(self, buch: str, seiten: list[Seite]) -> int:
        """Schreibt Seiten und Zuordnungen einer Fassung (ersetzt, was für diese Seiten schon da war: ein abgebrochenes
        Stück läuft so ohne Doppel noch einmal). Gibt die Zahl der Seiten ohne Einordnung zurück."""
        ohne = 0
        for s in seiten:
            self._v.execute("DELETE FROM zuordnung WHERE buch=? AND pfad=?", (buch, s.pfad))
            self._v.execute("INSERT OR REPLACE INTO seite (buch, pfad, titel, abdruck) VALUES (?,?,?,?)",
                            (buch, s.pfad, s.titel, s.abdruck))
            treffer: dict[str, Treffer] = {}
            for e in s.etiketten:
                t = self.treffer(e)
                if t and (t.kategorie not in treffer or treffer[t.kategorie].sicherheit < t.sicherheit):
                    treffer[t.kategorie] = t
            for t in treffer.values():
                urteil = self._entscheidung.get((s.pfad, t.kategorie))
                if urteil == "nein":
                    continue
                sicherheit, herkunft = (SICHER, "nutzer") if urteil == "ja" else (t.sicherheit, t.herkunft)
                self._v.execute("INSERT INTO zuordnung (kategorie, buch, pfad, sicherheit, herkunft, etikett) VALUES (?,?,?,?,?,?)",
                                (t.kategorie, buch, s.pfad, sicherheit, herkunft, t.etikett))
            if not any(self._entscheidung.get((s.pfad, k)) != "nein" for k in treffer):
                ohne += 1
                offen = " | ".join(" / ".join(e) for e in s.etiketten)
                self._v.execute("INSERT INTO zuordnung (kategorie, buch, pfad, sicherheit, herkunft, etikett) VALUES (?,?,?,?,?,?)",
                                (OHNE, buch, s.pfad, 0.0, "offen", offen))
        return ohne


def entscheiden(v: sqlite3.Connection, buchname: str, fassungen: list[str], pfad: str, kategorie: str, urteil: str) -> None:
    """Bestätigt (`ja`) oder verwirft (`nein`) eine Zuordnung für das Buch über alle Fassungen; wirkt sofort."""
    v.execute("INSERT OR REPLACE INTO entscheidung (buchname, pfad, kategorie, urteil, zeit) VALUES (?,?,?,?,?)",
              (buchname, pfad, kategorie, urteil, datetime.now(UTC).isoformat(timespec="seconds")))
    for buch in fassungen:
        if urteil == "nein":
            alt = v.execute("SELECT etikett FROM zuordnung WHERE kategorie=? AND buch=? AND pfad=?", (kategorie, buch, pfad)).fetchone()
            v.execute("DELETE FROM zuordnung WHERE kategorie=? AND buch=? AND pfad=?", (kategorie, buch, pfad))
            if alt and not v.execute("SELECT 1 FROM zuordnung WHERE buch=? AND pfad=?", (buch, pfad)).fetchone():
                # war es die einzige Kategorie, steht die Seite nun ohne Einordnung (die KI-Stufe nimmt sie dort auf)
                v.execute("INSERT INTO zuordnung (kategorie, buch, pfad, sicherheit, herkunft, etikett) VALUES (?,?,?,0.0,'offen',?)",
                          (OHNE, buch, pfad, alt[0]))
        else:
            v.execute("UPDATE zuordnung SET sicherheit=?, herkunft='nutzer' WHERE kategorie=? AND buch=? AND pfad=?",
                      (SICHER, kategorie, buch, pfad))
    v.commit()
