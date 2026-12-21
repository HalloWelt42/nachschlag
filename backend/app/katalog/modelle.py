"""Was die Seite Kategorien vom Katalog sieht (HELF-541): Stand je Art, Oberkategorien mit ihren größten
Unterkategorien, eine Kategorie mit Pfad, Unterkategorien, Büchern und Artikeln."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from ..modell.buch import Art


class Katalogart(BaseModel):
    art: Art
    artikel: int = Field(description="Seiten aller Bücher dieser Art im Katalog")
    ohne: int = Field(description="davon ohne Einordnung")
    vorschlaege: int = Field(description="Zuordnungen unter der Schwelle (unsicher), noch nicht entschieden")
    zuletzt: str = Field("", description="wann zuletzt eine Fassung fertig eingeordnet wurde (ISO); leer: noch nie")


class Katalogstand(BaseModel):
    arten: list[Katalogart]
    laeuft: bool = Field(description="ein Job ordnet gerade")
    an: bool = Field(description="ordnet von selbst (Einstellung)")
    schwelle: float = Field(description="ab dieser Sicherheit gilt eine Zuordnung, darunter ist sie ein Vorschlag")


class Unterkategorie(BaseModel):
    kennung: str
    name: str
    artikel: int


class Oberkategorie(BaseModel):
    kennung: str
    name: str
    symbol: str
    artikel: int
    unter: list[Unterkategorie] = Field(description="die größten Unterkategorien")
    weitere: int = Field(description="so viele Unterkategorien mit Artikeln stehen nicht in `unter`")


class Katalogbaum(BaseModel):
    art: Art
    ober: list[Oberkategorie] = Field(description="Oberkategorien mit Artikeln, in der Folge des Grundgerüsts")


class Pfadteil(BaseModel):
    kennung: str
    name: str


class Buchzahl(BaseModel):
    buch: str = Field(description="Kennung der Fassung")
    artikel: int


class Katalogartikel(BaseModel):
    buch: str
    pfad: str
    titel: str
    etikett: str = Field(description="woher die Zuordnung kommt: das Etikett des Buchs (Pfad, Rubrik, Schlagwort)")
    kategorie: str = Field(description="Kennung der Kategorie, in der die Seite steht (die besonderste im Ast)")
    sicherheit: float
    herkunft: Literal["buch", "ki", "nutzer", "offen"] | str
    vorschlag: bool = Field(description="unter der Schwelle: lässt sich bestätigen oder verwerfen")


class Kategorieansicht(BaseModel):
    art: Art
    kennung: str
    name: str
    pfad: list[Pfadteil] = Field(description="von der Oberkategorie bis hierher")
    unter: list[Unterkategorie] = Field(description="alle Unterkategorien mit Artikeln, die größten zuerst")
    buecher: list[Buchzahl] = Field(description="Artikel je Buch im ganzen Ast")
    gesamt: int = Field(description="Artikel im ganzen Ast (mit Filter je Buch: in diesem Buch)")
    artikel: list[Katalogartikel] = Field(description="ein Abschnitt davon, nach Titel")
    weiter: str = Field("", description="Marke für den nächsten Abschnitt (als `nach`); leer: das waren alle")


class Fortsetzung(BaseModel):
    """Wo jede Quelle beim letzten Abschnitt stand: so kostet jeder Abschnitt gleich viel, wie weit auch gescrollt ist."""
    eigen: tuple[str, str, str] | None = Field(None, description="zuletzt gezeigt aus Büchern mit eigenem Index: "
                                                                    "Ordnung des Titels, Buch, Pfad")
    wikis: dict[str, int] = Field(default_factory=dict, description="je Fassung eines Wikis die zuletzt gezeigte Seite")


class Entscheidung(BaseModel):
    buch: str = Field(min_length=1, description="Kennung der Fassung, in der die Seite steht")
    pfad: str = Field(min_length=1)
    kategorie: str = Field(min_length=1)
    urteil: Literal["ja", "nein"] = Field(description="ja: passt (gilt als sicher); nein: aus dieser Kategorie nehmen")
