"""Artikel je Kategorie im ganzen Ast (HELF-541): jede Seite zählt in ihrer Kategorie und allen darüber einmal, auch wenn
sie mehrfach im Ast steht. Vorberechnet, damit Übersicht und Kategorie nicht bei jedem Aufruf Zehntausende Zuordnungen
durch den Baum tragen (die Wikis bringen ihre Zahlen je Buch in `wikizahl` mit); neu gezählt, wenn eine Fassung fertig
eingeordnet ist, eine geht oder der Nutzer verwirft."""

from __future__ import annotations

import sqlite3

#: so tief steigt die Zählung höchstens auf (Schutz gegen einen Kreis im Baum)
TIEFE = 64


def zaehlen(v: sqlite3.Connection) -> None:
    ober = dict(v.execute("SELECT kennung, ober FROM kategorie"))
    seiten: dict[str, set[int]] = {}
    nummer: dict[tuple[str, str], int] = {}
    for kategorie, buch, pfad in v.execute("SELECT kategorie, buch, pfad FROM zuordnung"):
        n = nummer.setdefault((buch, pfad), len(nummer))
        k, tiefe = kategorie, 0
        while k and tiefe < TIEFE:
            menge = seiten.setdefault(k, set())
            if n in menge:            # hier schon gezählt, also auch in allen darüber
                break
            menge.add(n)
            k, tiefe = ober.get(k, ""), tiefe + 1
    v.execute("DELETE FROM zahl")
    v.executemany("INSERT INTO zahl (kennung, artikel) VALUES (?,?)", ((k, len(m)) for k, m in seiten.items()))
    # die Wikis zählen beim Einordnen selbst (je Buch, jede Seite einmal); Seiten verschiedener Bücher sind verschieden
    v.execute("""INSERT INTO zahl (kennung, artikel) SELECT kennung, sum(artikel) FROM wikizahl WHERE true GROUP BY kennung
                 ON CONFLICT(kennung) DO UPDATE SET artikel = artikel + excluded.artikel""")
