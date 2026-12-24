"""Nachschlag: liest jedes Buch der Bibliothek. Backend auf dem Gerüst des Appkerns.

    uvicorn app.main:app --port 8711
"""

import asyncio
import os
from datetime import datetime
from pathlib import Path
from typing import Any, get_args

import httpx
from fastapi import FastAPI

from appkern.app import Geruest
from appkern.einstellungen import Angebot, Option
from appkern.leitstelle import LeitstellenFehler
from appkern.verbund import VerbundFehler

from .anleitungen.api import router as anleitungen_router
from .mcp.api import router as mcp_router
from .mcp.werkzeuge import werkzeuge as mcp_werkzeuge
from .anleitungen.dienst import Anleitungen
from .api import router
from .ablagepfade import Ablagepfade
from .artikel import Artikelleser, original_weg, wege
from .bibliothek import Bibliothek
from .buecherlader import Buecherlader, Regeln as Laderregeln
from .bilder import Grossbilder
from .bilder.auftrag import Bilderjob
from .bilder.dienst import Steckbriefstufe
from .bilder.api import router as bilder_router
from .buecherlader.api import router as buecherlader_router, symbol_router as katalogsymbol_router
from .eigenindex.ablage import Eigenindizes
from .eigenindex.api import router as indexdienst_router
from .eigenindex.auftrag import Indexauftraege
from .einstellungen import ARTEN_JE_STUFE, AppEinstellungen
from .katalog.ablage import Katalogablage
from .katalog.api import router as katalog_router
from .katalog.job import Katalogjob
from .kategorien import schema as kategorienschema
from .kategorien.abfrage import Kategorienindex
from .kategorien.api import router as kategorien_router
from .kategorien.wikis import wiki
from bildholer.modelle import Regeln as Bildregeln
from .markdownablage import Markdownablage
from .originalansicht import Originalscheine
from .originalansicht.api import router as originalansicht_router
from .themen.ordnen import ThemenOrdner
from .themen.literatur import fuer_thema as literatur_fuer_thema
from .alsbuch.ablage import Buchablage
from .alsbuch.api import inhalt_router as buchdateien_router
from .alsbuch.api import router as alsbuch_router
from .alsbuch.bilder import Bildquelle
from .alsbuch.dienst import Buecher
from .alsbuch.vorlagen import Vorlagen
from .meins import Meins
from .stoebern.dienst import buchseite
from .zeitfenster import ZONE, Nachtfenster, Nachtwecker, nachts
from .meins.api import inhalt_router as notizbilder_router
from .meins.api import router as meins_router
from .meins.bilder import Notizbilder
from .register import Register
from .korrektur import Korrektor
from .korrektur.api import router as korrektur_router
from .sprache.api import router as sprache_router
from .uebersetzung import Artikeluebersetzer, Stellenuebersetzer, Uebersetzer
from .uebersetzung.api import router as uebersetzung_router
from .vorlesen import NichtBereit, Sprechdienst
from .vorlesen.stimmen import PRIVAT, Stimmenquelle
from .vorlesen.api import router as vorlesen_router
from .register.api import router as register_router
from .medien import Medien
from .medien.api import router as medien_router
from .stoebern import Stoebern
from .quellenarchiv import Quellenarchiv
from .sammlung import Sammlungen
from .ausprobieren import Ausprobieren
from .ausprobieren.api import router as ausprobieren_router
from .sammlung.api import router as sammlung_router
from .quellenarchiv.api import router as quellenarchiv_router
from .stoebern.api import router as stoebern_router
from .themen import Themen
from .themen.api import router as themen_router
from .zitieren.api import router as zitieren_router
from .fassung import FASSUNG, WURZEL
from .medienweg import Bildwege
from .modell.buch import Art as Buchart
from .modell.suche import Suchregeln
from .suche import Suche, Trefferbilder
from .suche.dienst import durchsuchbar
from .suche.anbindung import Bedeutungsanbindung
from .suche.einbettung import Einbettung
from .suche.einbettung_api import router as einbettung_router
from .vorgaben import Vorgaben
from .suche.bedeutung import FundusBedeutung


def app_bauen(daten: Path, transport: httpx.AsyncBaseTransport | None = None,
              lader_transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    """`transport` nur für Tests (Kellerwolke, Leitstelle und Fundus nachgestellt); der Bücherlader nimmt ihn mit, außer
    `lader_transport` ist gesetzt (der Probebetrieb stellt nur die Kellerwolke nach und liest das echte Verzeichnis)."""
    geruest = Geruest(name="Nachschlag", kennung="nachschlag", rolle="liest jede Quelle der Bibliothek", symbol="fa-book-open", symbolbild="/symbol-frei.svg",
                      farbe="#08758b", fassung=FASSUNG, daten=daten, einstellungen=AppEinstellungen,
                      oberflaeche=WURZEL / "frontend" / "dist", transport=transport,
                      gleichzeitig=4,                    # Indexbau, Übersetzungen, Sammlungen und der Job des Bildholers (spiegelt nur, HELF-537) nebeneinander, je Art höchstens einer
                      leitstelle_wahlweise=True)         # Nachschlag liest auch ohne KI (WIKI-11); was sie braucht, fehlt dann
    e = lambda: geruest.einstellungen.stand  # noqa: E731

    bibliothek = Bibliothek(lambda: e().buecher_ordner)
    # Kategorien aus den Datenabzügen von Wikimedia (WIKI-75): je Buch eine Datei im Unterordner der eigenen Indizes
    kategorienablage = Eigenindizes(lambda: str(Path(e().eigenindex_ordner) / "kategorien") if e().eigenindex_ordner else "",
                                    gueltig=kategorienschema.gueltig)
    kategorien = Kategorienindex(kategorienablage)
    scheine = Originalscheine.im_ordner(daten)          # Originalseiten mit Schein (WIKI-85)
    leser = Artikelleser(bibliothek, kategorien, original_weg(scheine))
    async def buchkennungen() -> list[str]:
        return [b.kennung for b in (await bibliothek.stand()).buecher]

    # in welchen Büchern die Bedeutungssuche sucht und wo jedes im Fundus liegt (HELF-542)
    anbindung = Bedeutungsanbindung(lambda: geruest.verbund, lambda: e().fundus_adresse, bibliothek.kennung_zum_buch)
    geruest.begleiter_anmelden(anbindung)

    async def fundus_geaendert(_stand: Any, geaendert: set[str]) -> None:
        if "fundus_adresse" in geaendert:                  # anderer Fundus: gleich neu abgleichen, nicht erst im Takt
            await anbindung.abgleichen()

    geruest.einstellungen.bei_aenderung(fundus_geaendert)
    einbettung = Einbettung(lambda: geruest.verbund, lambda: e().fundus_adresse, anbindung.anstossen)   # Stufe 6
    bedeutung = FundusBedeutung(lambda: geruest.verbund, lambda: e().fundus_adresse, anbindung.orte,
                                lambda: e().bedeutung_nachbewerten)
    eigen = Eigenindizes(lambda: e().eigenindex_ordner)
    quellen = Quellenarchiv(geruest.db, bibliothek, lambda b: durchsuchbar(b, eigen))   # Archiv der Quellen (WIKI-46)
    geruest.begleiter_anmelden(quellen)
    async def vorgewaehlte_buecher() -> list[str]:
        """Einstellung Bücher in der Suche (Namen, über Fassungen hinweg) als Kennungen der jüngsten Fassung (WIKI-79)."""
        return [k for name in e().suche_buecher if (k := await bibliothek.kennung_von(name))]

    trefferbilder = Trefferbilder(bibliothek, wege(bibliothek).medien)
    bildwege = Bildwege(bibliothek.gibt_es, trefferbilder.bild)      # Bilder gespeicherter Einträge (WIKI-97, WIKI-123)
    suche = Suche(bibliothek, bedeutung, lambda: e().bedeutung_warten_s,
                  trefferbilder, eigen, nutzbare=quellen.nutzbare, mischung=lambda: e().mischung,
                  vorgewaehlt=vorgewaehlte_buecher, nachliefern_s=lambda: e().bedeutung_nachliefern_s)
    indexauftraege = Indexauftraege(eigen, bibliothek, geruest.auftraege, lambda: e().indexdienst_schluessel.get_secret_value(),
                                    lambda: ARTEN_JE_STUFE[e().eigene_indizes], lambda: e().eigenindex_hoechstens_gb,
                                    nutzbare=quellen.nutzbare)

    # je Dienst eine Leitstelle mit seiner Vorgabe: bevorzugter Rechner und Vorrang aus den Einstellungen (WIKI-100)
    vorgaben = Vorgaben(lambda: geruest.leitstelle, e)
    stimmenquelle = Stimmenquelle(geruest, lambda: e().vertonung_adresse)      # eigene Stimmen: nur die Probe
    sprechdienst = Sprechdienst(vorgaben.leitstelle("vorlesen"), lambda: e().sprechdienst, lambda: e().vorlesestimme,
                                lambda: e().klondienst, stimmenquelle)
    meins = Meins(geruest.db, bibliothek.name_von, bibliothek.kennung_von, bildwege)
    # Notizen und Themen als Markdown in der Ablage der App (WIKI-23): Kellerwolke oder Datenordner (WIKI-11)
    ablage = lambda: geruest.ablage  # noqa: E731
    pfade = Ablagepfade(geruest.db)                      # wem welche Datei der Ablage gehört (WIKI-118, WIKI-119)
    markdown = Markdownablage(ablage, pfade, meins.notizen, meins.artikel_mit_notizen, lambda: e().adresse, lambda: e().notizen_als_markdown)
    geruest.begleiter_anmelden(pfade)
    geruest.begleiter_anmelden(meins)
    geruest.begleiter_anmelden(markdown)                 # nach Meins und den Pfaden: ordnet vorhandene Dateien zu
    themen = Themen(geruest.db, bibliothek.name_von, bibliothek.kennung_von, bildwege)
    # große Bilder (WIKI-80): Regeln aus den Einstellungen an den Bildholer, geöffnete und gelesene Artikel vormerken
    async def artikel_ab(buch: str, stelle: int, anzahl: int) -> tuple[list[str], int]:
        """Die nächsten Artikel eines Buchs in der Reihenfolge der Datei (Steckbriefbilder aller Artikel, WIKI-81)."""
        seite = await asyncio.to_thread(buchseite, bibliothek.archiv(buch), stelle, "vor", anzahl,
                                        lambda pfad: bibliothek.springt(buch, pfad))
        return [x.pfad for x in seite.eintraege], seite.naechste

    grossbilder = Grossbilder(lambda: e().bilder_ordner, lambda: e().bildholer_adresse, lambda: Bildregeln(
        an=e().bilder_an, abstand_s=e().bilder_abstand_s, wann=e().bilder_wann, nacht_von=e().nachts_von,
        nacht_bis=e().nachts_bis, breite=int(e().bilder_breite), platz_gb=e().bilder_platz_gb,
        bei_drosselung=e().bilder_bei_drosselung, absender=e().bilder_absender),
        lambda: e().bilder_an and e().bilder_beim_oeffnen, leser, [meins.artikel_aller, themen.artikel_aller],
        steckbriefe=Steckbriefstufe(
            lambda: e().bilder_an and e().bilder_steckbriefe and nachts(datetime.now(ZONE), e().nachts_von, e().nachts_bis),
            buchkennungen, artikel_ab, daten / "bilder_steckbriefe.json"))
    geruest.verbindung_anmelden("Bildholer", grossbilder.verbindung, wahlweise=True)
    geruest.begleiter_anmelden(themen)                   # nach Meins: Einträge lesen Lesestand und Notizen von dort
    geruest.begleiter_anmelden(grossbilder)              # nach Meins und Themen: liest deren Artikel
    geruest.begleiter_anmelden(Bilderjob(geruest.auftraege, grossbilder))   # der Bildholer als Job (HELF-537)
    # Katalog je Art (HELF-541): ordnet die Seiten der Bücher mit Kategoriedatei oder eigenem Index von selbst in Kategorien
    katalog = Katalogablage(lambda: e().eigenindex_ordner)
    geruest.begleiter_anmelden(Katalogjob(geruest.auftraege, katalog, eigen, kategorienablage, bibliothek, lambda: e().katalog_an))
    geruest.begleiter_anmelden(indexauftraege)
    kategorienauftraege = Indexauftraege(kategorienablage, bibliothek, geruest.auftraege,
                                         lambda: e().indexdienst_schluessel.get_secret_value(),
                                         lambda: list(get_args(Buchart)) if e().kategorien_aus_abzuegen else [],
                                         nutzbare=quellen.nutzbare, sorte="kategorien", art="kategorien", titel="Kategorien",
                                         passt=lambda b: wiki(b.kennung) is not None)
    geruest.begleiter_anmelden(kategorienauftraege)
    uebersetzer = Uebersetzer(geruest.db, vorgaben.leitstelle("uebersetzung"), lambda: e().suchmodell)
    geruest.begleiter_anmelden(uebersetzer)
    artikeluebersetzer = Artikeluebersetzer(geruest.db, geruest.auftraege, bibliothek, leser, vorgaben.leitstelle("uebersetzung"),
                                            lambda: e().suchmodell)
    geruest.begleiter_anmelden(artikeluebersetzer)
    geruest.verbindung_anmelden("Index-Dienst", indexauftraege.verbindung, wahlweise=True)

    # Was das System kennt, ist kein Textfeld: die Bücher der Bibliothek als Auswahl, der Fundus aus dem Verzeichnis
    async def buchnamen() -> Angebot:
        """Bücher in der Suche: je Buch einmal, über den Namen (gilt für jede Fassung)."""
        stand = await bibliothek.stand()
        je = {b.name: b for b in sorted(stand.buecher, key=lambda b: b.stand)}
        return Angebot(optionen=[Option(wert=n, titel=b.titel, hinweis=f"{b.sprache}, {b.artikel} Artikel") for n, b in sorted(je.items())],
                       eigener_wert=False, stand=f"{len(je)} Bücher")

    geruest.einstellungen.anbieten("suche_buecher", buchnamen)
    geruest.einstellungen.anbieten("hoerdienst", geruest.leitstelle_angebot("hoeren"))
    geruest.einstellungen.anbieten("sprechdienst", geruest.leitstelle_angebot("stimme"))
    geruest.einstellungen.anbieten("klondienst", geruest.leitstelle_angebot("stimme_klonen"))
    geruest.einstellungen.anbieten("vertonung_adresse", geruest.verbund.angebot("Vertonung", "vertonung", lambda: e().vertonung_adresse))

    async def stimmen() -> Angebot:
        """Die eigenen Stimmen, die die Vertonung freigibt, und der Katalog des Sprechdienstes, jedes Mal von dort;
        leer: die Vorgabe des Sprechdienstes."""
        optionen, stand = [Option(wert="", titel="Vorgabe des Sprechdienstes", gruppe="Eingebaut")], []
        try:
            eigene = await stimmenquelle.eigene()
            optionen[:0] = [Option(wert=PRIVAT + s.id, titel=s.name, hinweis="eigene Stimme, für Nachschlag freigegeben", gruppe="Deine Stimmen")
                            for s in eigene]                       # die eigenen zuerst (Stimmwahl der Vorleseleiste, HELF-537)
            stand.append(f"{len(eigene)} eigene")
        except VerbundFehler as f:
            stand.append(f"Vertonung antwortet nicht: {f.meldung}")
        try:
            katalog = await sprechdienst.katalog()
            optionen += [Option(wert=s, titel=s, hinweis="Katalog", gruppe="Eingebaut") for s in katalog]
            stand.append(f"{len(katalog)} im Katalog")
        except (LeitstellenFehler, NichtBereit) as f:
            stand.append(f"Katalog nicht erreichbar: {f}")
        return Angebot(optionen=optionen, eigener_wert=False, stand=", ".join(stand))

    geruest.einstellungen.anbieten("vorlesestimme", stimmen)
    geruest.einstellungen.anbieten("suchmodell", geruest.leitstelle_angebot("text"))
    geruest.einstellungen.anbieten("fundus_adresse", geruest.verbund.angebot("Fundus", "fundus", lambda: e().fundus_adresse))
    # alle Anbindungen sind wahlweise (WIKI-11): nicht eingerichtet zeigt die Oberfläche sie nicht
    geruest.verbund.anmelden("Fundus", lambda: e().fundus_adresse, wahlweise=True)
    geruest.verbund.anmelden("Codeschmiede", lambda: e().codeschmiede_adresse, wahlweise=True)   # Ausprobieren (WIKI-48)
    geruest.einstellungen.anbieten("codeschmiede_adresse",
                                   geruest.verbund.angebot("Codeschmiede", "codeschmiede", lambda: e().codeschmiede_adresse))
    geruest.verbund.anmelden("Vertonung", lambda: e().vertonung_adresse, wahlweise=True)   # nur Proben eigener Stimmen

    # Nachtfenster (Über Nacht): ein Wecker für alle Dienste, die Aufträge für heute Nacht zurückstellen
    nacht = Nachtfenster(lambda: (e().nachts_von, e().nachts_bis))
    geruest.begleiter_anmelden(Nachtwecker(geruest.auftraege, nacht))
    # Stapelarbeit je Sammlung (WIKI-44): jede Arbeit mit eigener Stimme spricht über einen eigenen Sprechdienst
    sammlungen = Sammlungen(geruest.db, geruest.auftraege, themen, bibliothek, leser, artikeluebersetzer,
                            lambda stimme: Sprechdienst(vorgaben.leitstelle("vorlesen"), lambda: e().sprechdienst,
                                                        lambda: stimme or e().vorlesestimme, lambda: e().klondienst, stimmenquelle,
                                                        prioritaet="hintergrund"),
                            vorgaben.leitstelle("buch"), lambda: e().suchmodell, ablage, pfade,
                            lambda: (e().nachts_von, e().nachts_bis))
    geruest.begleiter_anmelden(sammlungen)

    # Als Buch (WIKI-45): ein Thema wird ein Buch (EPUB und PDF) nach einer Vorlage, umgeformt über die Leitstelle
    async def literatur(konto: str, thema) -> str:
        return await literatur_fuer_thema(thema, bibliothek, leser, await meins.notizen(konto), "einfach")

    buecher = Buecher(geruest.db, geruest.auftraege, themen, bibliothek, leser, artikeluebersetzer, meins.notizen, literatur,
                      Vorlagen(ablage), Buchablage(ablage, pfade),
                      Bildquelle(bibliothek, grossbilder.finden), vorgaben.leitstelle("buch"), lambda: e().buchmodell, nacht)
    geruest.begleiter_anmelden(buecher)
    geruest.einstellungen.anbieten("buchmodell", geruest.leitstelle_angebot("text"))
    # Rechner je Dienst: "Leitstelle entscheidet" und die Rechner, auf denen der gewählte Dienst gerade liegt (WIKI-100)
    geruest.einstellungen.anbieten("vorlesen_rechner", geruest.leitstelle_rechner_angebot(lambda: (e().sprechdienst, e().klondienst)))
    geruest.einstellungen.anbieten("spracheingabe_rechner", geruest.leitstelle_rechner_angebot(lambda: e().hoerdienst))
    geruest.einstellungen.anbieten("uebersetzung_rechner", geruest.leitstelle_rechner_angebot(lambda: e().suchmodell))
    geruest.einstellungen.anbieten("buch_rechner", geruest.leitstelle_rechner_angebot(lambda: e().buchmodell))

    # Bücherlader (WIKI-57): Verzeichnis durchsehen, Neues melden, Abos laden; schreibt als Einziger in den Ordner der Bücher
    def laderregeln() -> Laderregeln:
        s = e()
        return Laderregeln(
            ordner=Path(s.buecher_ordner), pruefsummen=s.pruefsummen_adresse.strip(),
            sprachen=frozenset(k for k, an in (("de", s.sprache_deutsch), ("en", s.sprache_englisch),
                                               ("mul", s.sprache_mehrsprachig)) if an),
            durchsicht=s.durchsicht, neue_fassung=s.neue_fassung, laden_wann=s.laden_wann,
            fenster=(s.nachts_von, s.nachts_bis), reserve=int(s.reserve_gb * 1024**3),
            hoechstens=int(s.buecher_hoechstens_gb * 1024**3), vorige_tage=s.vorige_tage,
            liste=Path(s.bibliotheksliste) if s.bibliotheksliste.strip() else None)

    async def fundus_dateien() -> set[str] | None:
        """Dateien, die der Fundus noch einliest (WIKI-58): ohne Fundus keine; antwortet er nicht, unbekannt."""
        if not e().fundus_adresse.strip():
            return set()
        try:
            antwort = await geruest.verbund.anfrage("GET", e().fundus_adresse, "/api/v1/quellenstand/dateien")
            return set(antwort.json().get("dateien", []))
        except (VerbundFehler, ValueError):
            return None

    async def nach_loeschen(kennung: str, letzte: bool) -> None:
        """Ein Buch ist gelöscht (WIKI-77) oder seine vorige Fassung nach der Frist entfernt: der Vermerk im Archiv geht,
        die Kategorien der Fassung auch (die neue Fassung baut ihre eigenen, WIKI-75); der eigene Index nur mit der
        letzten Fassung (sonst bleibt er Vorlage für den Index einer anderen Fassung, WIKI-58)."""
        await quellen.vergessen(kennung)
        kategorienablage.entfernen(kennung)
        katalog.ueberall_entfernen(kennung)
        if letzte:
            eigen.entfernen(kennung)

    lader = Buecherlader(geruest.db, geruest.auftraege, laderregeln, quellen.von_hand_aktiv,
                         transport=lader_transport or transport, in_gebrauch=fundus_dateien, nach_loeschen=nach_loeschen,
                         symbolordner=daten / "katalogsymbole")
    geruest.begleiter_anmelden(lader)
    # eine Regel zum Zurückstellen für alle Dienste: Sammlungen warten auf die Nacht, Laden mit "nur nachts" auch
    geruest.auftraege.zurueckstellen_wenn(lambda a: sammlungen.zurueckstellen(a) or lader.zurueckstellen(a)
                                          or buecher.zurueckstellen(a))

    app = geruest.fastapi()
    app.state.geruest = geruest
    app.state.bibliothek = bibliothek
    app.state.indexauftraege = indexauftraege
    app.state.kategorienauftraege = kategorienauftraege
    app.include_router(router(geruest, bibliothek, leser, suche, quellen,
                              suchregeln=lambda: Suchregeln(vorschlaege=e().vorschlaege, an_der_stelle=e().an_der_stelle),
                              eigen=eigen, grossbilder=grossbilder))
    app.include_router(originalansicht_router(bibliothek, scheine))
    app.include_router(mcp_router(geruest, mcp_werkzeuge(bibliothek, suche, leser)))   # MCP-Werkzeuge für KI (WIKI-78)
    app.include_router(quellenarchiv_router(geruest, quellen))
    app.include_router(buecherlader_router(geruest, lader))
    app.include_router(katalogsymbol_router(geruest, lader))
    app.include_router(sammlung_router(geruest, sammlungen, stimmen))
    app.include_router(ausprobieren_router(geruest, Ausprobieren(lambda: geruest.verbund, lambda: e().codeschmiede_adresse)))
    notizbilder = Notizbilder(meins, ablage)
    app.include_router(meins_router(geruest, meins, notizbilder, markdown))
    app.include_router(notizbilder_router(geruest, notizbilder))                 # Bilder für <img> (Cookie)
    app.include_router(themen_router(geruest, themen, suche, bibliothek, meins, leser, markdown,
                                     ThemenOrdner(geruest.auftraege, themen, leser, vorgaben.leitstelle("uebersetzung"), lambda: e().suchmodell)))
    app.include_router(zitieren_router(geruest, bibliothek, leser))
    app.include_router(alsbuch_router(geruest, buecher))
    app.include_router(buchdateien_router(geruest, buecher))   # Herunterladen (Cookie)
    app.include_router(medien_router(geruest, Medien(leser, suche, lambda buch, pfad: grossbilder.finden(buch, pfad) is not None)))
    async def themenartikel(konto: str) -> list[tuple[str, str]]:
        """Buch (heutige Fassung) und Pfad jedes Artikels in den Themen des Kontos (Stöbern: nahe an meinen Themen)."""
        return [(k, z.pfad) for z in await themen.zuordnung(konto) if (k := await bibliothek.kennung_von(z.buch_name))]

    app.include_router(stoebern_router(geruest, Stoebern(bibliothek, leser, suche, meins.gelesen, eigen, themenartikel)))
    app.include_router(register_router(geruest, Register(bibliothek, eigen)))
    app.include_router(anleitungen_router(geruest, Anleitungen(bibliothek, eigen, wege(bibliothek))))
    app.include_router(uebersetzung_router(geruest, uebersetzer, artikeluebersetzer,
                                           Stellenuebersetzer(vorgaben.leitstelle("uebersetzung"), lambda: e().suchmodell)))
    app.include_router(vorlesen_router(geruest, sprechdienst))     # Vorlesen über die Leitstelle (WIKI-43)
    app.include_router(sprache_router(geruest, lambda: e().hoerdienst, vorgaben.leitstelle("spracheingabe")))
    app.include_router(korrektur_router(geruest, Korrektor(eigen.alle, vorgaben.leitstelle("uebersetzung"), lambda: e().suchmodell),
                                         an=lambda: e().tippfehler))
    app.include_router(kategorien_router(geruest, kategorien))
    app.include_router(katalog_router(geruest, katalog, bibliothek, geruest.auftraege, lambda: e().katalog_an,
                                      lambda: e().katalog_schwelle, kategorienablage.datei))
    app.include_router(bilder_router(geruest, grossbilder))
    app.include_router(einbettung_router(geruest, einbettung))
    app.include_router(indexdienst_router([indexauftraege, kategorienauftraege]))   # nur mit dem Schlüssel des Index-Dienstes
    # unter /lesen trägt der Weg Pfade aus Büchern, oft mit Punkt (function.array-map.php): immer eine Seite
    geruest.oberflaeche_ausliefern(app, seiten=["lesen"])
    return app


def daten_ordner() -> Path:
    """Wo die App ihre Daten hält: `NACHSCHLAG_DATEN` (im Container /app/daten), sonst daten/ im Repo."""
    return Path(os.environ.get("NACHSCHLAG_DATEN") or WURZEL / "daten")


app = app_bauen(daten_ordner())
