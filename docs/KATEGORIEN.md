# Kategorien je Art (HELF-541)

Die Seite Kategorien ordnet die Artikel aller Bücher einer Art in einem gemeinsamen Katalog mit Ober- und
Unterkategorien. Ein Artikel kann in mehreren Kategorien stehen. Der Katalog entsteht von selbst und läuft weiter, wenn
neue Bücher oder Fassungen kommen. Entschieden im Chat am 21.12.2026:

- geordnet werden Artikel, gemeinsam je Art (Nachschlagewerk, Dokumentation, Frage und Antwort, Anleitung ...)
- Herkunft: zuerst, was die Bücher mitbringen; die lokale KI ordnet nur, was danach übrig bleibt
- Toleranzen: Schreibweisen zusammenführen, unsichere Zuordnungen als Vorschlag markieren, robust bei Abbruch und
  ZIM-Wechsel, fehlende Angaben auffangen

## Begriffe

- **Katalog**: je Art ein Baum aus Kategorien. Das Grundgerüst (Oberkategorien und erste Unterkategorien) steht je Art in
  einer Datei (`backend/app/katalog/grundgeruest/<art>.toml`), mit Namen, Symbol und Synonymen (Deutsch und Englisch).
- **Etikett**: was ein Buch an einer Seite mitbringt, mit seiner Herkunft: Kategorie (Wikipedia-Abzug, Klexikon),
  Schlagwort (Frage und Antwort), Rubrik oder Brotkrume (Dokumentation), Geräteast (Anleitungen), Pfad.
- **Zuordnung**: Seite eines Buchs in einer Kategorie des Katalogs, mit Herkunft und Sicherheit (0 bis 1).

## Wie eine Seite in den Katalog kommt

Die Arbeit hängt an den Etiketten, nicht an den Artikeln: Millionen Seiten teilen sich wenige Tausend Etiketten.

1. **Etiketten lesen** aus dem eigenen Index der Fassung (er kennt Rubrik, Schlagwörter, Geräteast und je Seite einen
   Abdruck ihres Inhalts) und aus der Kategoriendatei (Wikipedia). Neu gelesen wird nur, was sich seit der vorigen
   Fassung geändert hat (Abdruck); der Rest wird übernommen.
2. **Schreibweisen zusammenführen**: jedes Etikett wird gefaltet (Groß und Klein, Umlaute wie ihr Grundlaut, Bindestrich
   und Unterstrich wie Leerzeichen, Fassungsnummern ab: `java-8` wie `java`, einfache Mehrzahl). Gleich gefaltete
   Etiketten sind ein Etikett.
3. **Etikett auf Kategorie**: zuerst über Namen und Synonyme des Grundgerüsts (sicher, 1,0). Bei Wikipedia über den Baum
   der Kategorien nach oben, bis eine zugeordnete Kategorie kommt (Sicherheit sinkt je Stufe). Was dann noch fehlt und
   häufig ist, legt die lokale KI einer Kategorie zu oder schlägt eine neue Unterkategorie vor (mit Sicherheit).
4. **Seiten ohne Etikett** (fehlende Angaben): Titel und Einleitung gehen in kleinen Stapeln an die lokale KI. Sie wählt
   aus dem Katalog der Art, sonst landet die Seite in "Ohne Einordnung".
5. **Schwelle**: Zuordnungen unter der eingestellten Sicherheit (Einstellung, Vorgabe 0,7) stehen nur als Vorschlag da.
   Bestätigen oder Verwerfen gilt für das Buch über alle Fassungen (Buchname ohne Datum, Pfad).

## Ablage

- `katalog/<art>.sqlite` (je Art): Kategorien (Baum, Herkunft Grundgerüst, KI oder Nutzer), Etiketten mit Faltung und
  Zuordnung, Zuordnungen je Seite (Buch, Fassung, Pfad, Kategorie, Herkunft, Sicherheit), Entscheidungen des Nutzers je
  Buch, Fortschritt je Fassung und Stufe.
- Die Zuordnungen gehören zur Fassung und werden beim Wechsel aus der vorigen übernommen, soweit der Abdruck gleich ist.
  Entscheidungen des Nutzers und KI-Zuordnungen von Etiketten gehören zum Buch bzw. zur Art und bleiben.

## Job

"Kategorien ordnen" (Jobliste, Art `katalog`; `kategorien` baut die Kategoriendateien der Wikis): läuft je Fassung in
Stücken zu 2.000 Seiten, schreibt den Stand nach jedem Stück in die Ablage und setzt nach Abbruch oder Neustart dort fort.
Ein Begleiter sieht alle zehn Minuten nach und reiht ein, was fällig ist: eine Fassung mit eigenem Index, die noch nicht
oder nicht mehr passend eingeordnet ist (neuer Index, geändertes Grundgerüst oder neue Fassung der Regeln, `REGELN` in
`ordnen.py`). Fassungen, die nicht mehr gelten (gelöscht, ins Archiv ersetzt, Thema eines Bündels), nimmt er heraus;
lässt sich eine Datei der Bibliothek nicht öffnen, bleibt alles, wie es ist. Einstellungen unter Kategorien: an oder aus,
Schwelle (Vorgabe 0,7). Die KI-Stufen laufen
über die Leitstelle mit eigener Vorgabe (Dienst `kategorien`), nachrangig, und lassen sich in den Einstellungen
ausschalten.

## Seite

`/kategorien/<art>/<kategorie>` (Entwurf Lesesaal, Fassung 2, `js/seiten/kategorien.js`): oben die Arten als Wahl (am
Telefon nur Symbole), darunter die Oberkategorien als Raster mit ihren fünf größten Unterkategorien und Zahlen; eine Kategorie zeigt ihre Unterkategorien und die Artikel aus allen Büchern, mit Filter je
Buch. Vorschläge tragen ein Zeichen und lassen sich bestätigen oder verwerfen. "Ohne Einordnung" zeigt, was noch fehlt.

Die Artikel kommen in Abschnitten zu 50 und laden beim Rollen von selbst nach, ohne Seiten und ohne Knopf. Jeder
Abschnitt bringt die Marke `weiter` mit: je Wiki die zuletzt gezeigte Seite, für die Bücher mit eigenem Index Titel,
Buch und Pfad. So kostet jeder Abschnitt gleich viel, wie weit auch gerollt ist. Den Ast einer Kategorie löst jeder
Abruf einmal in temporäre Tabellen auf (Kennungen und Nummern) statt je Buch neu. Gemessen am 22.12.2026 auf dem Pi
mit zehn Wikis (10,5 Mio. Artikel): Geographie (1,85 Mio. Artikel, 190.682 Kategorien im Ast) von 11,7 s auf rund
1 s je Abschnitt, Tiere 0,2 s. Bestätigen und Verwerfen ändern die Liste an Ort und Stelle, die gerollte Stelle bleibt.

## Stufen

1. Grundgerüst je Art, Etiketten aus dem eigenen Index (Rubrik, Schlagwörter, Geräteast), Faltung, Zuordnung über Namen
   und Synonyme, Ablage, Job mit Fortsetzen, Seite. Fertig (21.12.2026). Ein neuer Index einer Fassung ordnet sie bis
   Stufe 4 von vorn ein (iFixit mit 103.681 Seiten in wenigen Sekunden).
2. Wikis über ihre Kategoriedateien (`katalog/wiki.py`). Fertig für alle Wikis mit Kategoriedatei (22.12.2026); Klexikon
   und andere ZIM ohne Kategoriedatei folgen über die Kategorieseiten im ZIM. Sparsam (Nutzer: "ökonomisch den Speicher
   halten"): der Katalog kopiert keine Titel oder Texte, er hält je Seite nur Nummern (Katalog-Kategorie, Buch, Seite der
   Kategoriedatei, Sicherheit) und die Zahl der Artikel je Kategorie und Buch. Titel und Pfad liest die Seite beim
   Anzeigen aus der Kategoriedatei; jede Quelle liefert in der Ordnung der Titel, gemischt wird beim Lesen.
   - Startpunkte sind die Wiki-Kategorien, deren Titel ein Name oder Synonym des Grundgerüsts ist. Von dort geht es bis
     zur Tiefe 5 über die Unterkategorien; jede Wiki-Kategorie gehört zu den Zielen, die sie auf dem kürzesten Weg
     erreicht. Die erste echte Themenkategorie des Wegs wächst als Unterkategorie; Gliederungen ("... nach ...",
     Listen, Kategorien ohne Seiten) werden übersprungen, Kategorien über das Wiki selbst ("Wikipedia:Exzellent") und
     über Namen ("... als Namensgeber für einen Asteroiden") tragen nichts.
   - Eine Seite steht in den Zielen ihrer nächstgelegenen Kategorien. Gemessen an der deutschen Wikipedia (3,08
     Millionen Seiten): ohne diese Regel stand die Hälfte aller Seiten unter Staaten, weil Länder- und Ortskategorien
     alles über das Land enthalten; mit ihr sind 87 % eingeordnet.
   - Sicherheit 1,0 am Startpunkt, je Schritt 0,05 weniger (Tiefe 5: 0,75). Über der Vorgabe der Schwelle sind das keine
     Vorschläge; wer die Schwelle hebt, bekommt die weiten Wege zum Prüfen.
   - Tiere über die Systematik (Vielzellige Tiere, Wirbeltiere, Gliederfüßer, Weichtiere ...), nicht über die Zoologie:
     die enthält Immunologie, Neurobiologie und Verhalten und zog Chemikalien in die Tiere.
   - Eine Fassung ordnet sich in einem Schritt ein und schreibt erst am Ende (abgebrochen bleibt der alte Stand). Auf
     dem Mac gemessen: deutsche Wikipedia 37 s, 0,6 GB Speicher, Katalog 246 MB; eine Kategorie öffnet in 0,01 s
     (Tiere) bis 0,7 s (Geographie, ein Fünftel aller Seiten).
3. Lokale KI für offene Etiketten und Seiten ohne Etikett, Schwelle, Vorschläge bestätigen.
4. Fassungswechsel: Übernahme nach Abdruck, Entscheidungen bleiben.
