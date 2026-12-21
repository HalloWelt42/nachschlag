"""Der Bildholer als Job (HELF-537): ein Auftrag, solange er holt; Fortschritt seit Beginn des Laufs; endet, wenn
alles geholt ist; Abbrechen hält den Bildholer an."""

from __future__ import annotations

import pytest

from appkern.auftraege import AuftragAbgebrochen

from app.bilder.auftrag import Bilderjob, schritt
from bildholer.modelle import Bildzeile, Stand


def stand(geladen: int, offen: int, zustand: str = "laeuft") -> Stand:
    return Stand(zustand=zustand, abstand_s=3, geladen=geladen, heute=0, belegt_bytes=0, platz_bytes=1, fehlgeschlagen=2,
                 offen={"1": offen} if offen else {}, zuletzt=[Bildzeile(quelle="de.wikipedia.org", name="Fuchs.jpg", breite=1280,
                                                                        original=4000, am="2026-12-21T22:00:00+01:00")])


class Bilder:
    def __init__(self, staende: list[Stand]) -> None:
        self.staende, self.angehalten = staende, False

    async def stand(self) -> Stand | None:
        return self.staende.pop(0) if len(self.staende) > 1 else self.staende[0]

    async def anhalten(self, an: bool) -> None:
        self.angehalten = an


class Auftraege:
    def __init__(self) -> None:
        self.arten, self.eingereiht = [], []

    def anmelden(self, *arten) -> None:
        self.arten += arten

    async def einreihen(self, art, eingabe, *, von=""):
        self.eingereiht.append((art, von))


class Kontext:
    def __init__(self, abbrechen_nach: int | None = None) -> None:
        self.zwischenstand: dict = {}
        self.schritte: list[tuple[float | None, str]] = []
        self.abbrechen_nach = abbrechen_nach

    async def pruefen(self) -> None:
        if self.abbrechen_nach is not None and len(self.schritte) >= self.abbrechen_nach:
            raise AuftragAbgebrochen()

    async def fortschritt(self, anteil, text="", phase=None) -> None:
        self.schritte.append((anteil, text))

    async def merken(self, **werte) -> None:
        self.zwischenstand.update(werte)


async def _nichts(_s: float) -> None:
    return None


async def test_auftrag_nur_solange_er_holt():
    a = Auftraege()
    job = Bilderjob(a, Bilder([stand(10, 0, "wartet")]), schlafen=_nichts)          # type: ignore[arg-type]
    await job.pruefen()
    assert a.eingereiht == [] and a.arten[0].name == "grossbilder" and not a.arten[0].wiederholbar
    job._bilder = Bilder([stand(10, 5)])                                              # type: ignore[assignment]
    await job.pruefen()
    assert a.eingereiht == [("grossbilder", "Bildholer")]


async def test_fortschritt_seit_beginn_und_ende_wenn_alles_geholt():
    job = Bilderjob(Auftraege(), Bilder([stand(100, 4), stand(102, 2), stand(104, 0)]), schlafen=_nichts)  # type: ignore[arg-type]
    k = Kontext()
    ergebnis = await job._arbeit(k)                                                  # type: ignore[arg-type]
    assert k.schritte[0] == (0.0, "0 geholt, 4 offen, zuletzt Fuchs.jpg, 2 in der Quelle nicht zu haben")
    assert k.schritte[1][0] == 0.5
    assert ergebnis == {"geholt": 4, "offen": 0, "nicht_zu_haben": 2, "grund": "alles Vorgemerkte geholt"}


async def test_abbrechen_haelt_den_bildholer_an():
    bilder = Bilder([stand(1, 9)])
    with pytest.raises(AuftragAbgebrochen):
        await Bilderjob(Auftraege(), bilder, schlafen=_nichts)._arbeit(Kontext(abbrechen_nach=1))  # type: ignore[arg-type]
    assert bilder.angehalten


def test_schritt_mit_tausendern():
    assert schritt(1234, 56789, stand(0, 1)).startswith("1.234 geholt, 56.789 offen")
