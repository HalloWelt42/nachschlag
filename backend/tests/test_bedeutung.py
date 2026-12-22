"""Bedeutungssuche über den Fundus (HELF-542): Passung aus der Nachbewertung, sonst aus Bedeutung oder Rangfusion."""

from app.suche.bedeutung import _passung


def test_passung_nachbewertet_sonst_bedeutung_sonst_rangfusion():
    assert _passung({"passung": 0.93, "dicht": 0.81, "rrf": 0.03}) == 0.93
    assert _passung({"passung": None, "dicht": 0.81, "rrf": 0.03}) == 0.81      # Nachbewerter kalt: ohne passung
    assert _passung({"passung": None, "dicht": None, "rrf": 0.03}) == 0.03      # nur über die Wörter gefunden
    assert _passung({"passung": 0.0, "dicht": 0.5}) == 0.0                      # null passt, ist kein fehlender Wert
    assert _passung({}) == 0.0
