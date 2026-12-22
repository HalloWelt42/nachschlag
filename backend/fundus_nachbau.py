"""Nachgestellter Fundus für den Probebetrieb (HELF-542, Stufe 6): Bücher, Reihenfolge, Vorschau und Schalten, im Speicher
und weg nach dem Neustart. Die Zahlen folgen dem echten Fundus vom 22.12.2026, damit Labels und Angaben der Bibliothek
wie im Betrieb aussehen. Gesucht wird hier nicht (Bedeutungssuche antwortet leer)."""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import httpx

KLEIN = "https://leitstelle.probe/v1/dienste/vektorspeicher-klein"


def _ort(name: str, vorsilbe: str, speicher: str = KLEIN) -> dict:
    return {"fundus": "https://fundus.probe", "sammlung": name, "sammlung_name": name, "vorsilbe": vorsilbe,
            "collection": f"fundus_{name.lower().replace(' ', '-')}", "vektorspeicher": speicher, "modell": "bge-m3", "dimension": 1024}


def _fassung(fassung: str, zustand: str, artikel: int, zugefuehrt: int, abschnitte: int, eingebettet: int) -> dict:
    return {"fassung": fassung, "zustand": zustand, "artikel": artikel, "zugefuehrt": zugefuehrt, "abschnitte": abschnitte,
            "eingebettet": eingebettet, "anteil": eingebettet / abschnitte if abschnitte else 0.0, "restdauer_s": None, "fertig": None}


BUECHER = [
    {"buch": "lastcodex.org_de_all", "titel": "The Last Codex", "zustand": "an", "grund": "In der Reihe; vorher kommen die Quellen davor dran",
     "fassungen": [_fassung("lastcodex.org_de_all_2026-11", "fertig", 376, 374, 4413, 4284)],
     "ort": _ort("The Last Codex", "zim:lastcodex.org_de_all/"), "groesse_bytes": 16114164, "form": "float16, dicht und wörtlich, mit Text"},
    {"buch": "klexikon_de_all_maxi", "titel": "Klexikon - das Kinderlexikon", "zustand": "an", "grund": "In der Reihe; vorher kommen die Quellen davor dran",
     "fassungen": [_fassung("klexikon_de_all_maxi_2026-11", "laeuft", 3672, 1104, 4129, 0)],
     "ort": _ort("Klexikon", "zim:klexikon_de_all_maxi/"), "groesse_bytes": None, "form": "float16, dicht und wörtlich, mit Text"},
    {"buch": "probe_de_all", "titel": "Probe", "zustand": "ruht", "grund": "",
     "fassungen": [_fassung("probe_de_all_2026-01", "fertig", 120, 120, 800, 800)],
     "ort": _ort("Probe", "wikipedia:de/", "https://leitstelle.probe/v1/dienste/vektorspeicher"), "groesse_bytes": 3_400_000,
     "form": "float32, dicht und wörtlich, mit Text"},
] + [{"buch": b, "titel": t, "zustand": "aus", "grund": "", "fassungen": [], "ort": None, "groesse_bytes": None, "form": ""}
     for b, t in [("dateiformate_de_all", "Dateiformate"), ("wikipedia_de_medicine_maxi", "WikiMed Medizin Enzyklopädie"),
                  ("ifixit_de_all", "iFixit in German"), ("probedoku_en_php", "PHP Docs")]]

#: Reihenfolge: andere Quellen des Fundus zwischen den Büchern
REIHE = [("q-web", "Svelte 5", "fertig"), ("q-codex", "The Last Codex", "wartet"), ("q-ordner", "Dokumente", "fertig"),
         ("q-klexikon", "Klexikon - das Kinderlexikon", "rechnet"), ("q-probe", "Probe", "fertig")]
QUELLE = {"lastcodex.org_de_all": "q-codex", "klexikon_de_all_maxi": "q-klexikon", "probe_de_all": "q-probe"}


class Fundus:
    def __init__(self) -> None:
        self.buecher = deepcopy(BUECHER)
        self.reihe = list(REIHE)
        self.zeichen: dict[str, str] = {}
        self.quelle = dict(QUELLE)

    def _plaetze(self) -> list[dict]:
        plaetze = []
        for i, (k, name, zustand) in enumerate(self.reihe, start=1):
            buch = next((b for b in self.buecher if self.quelle.get(b["buch"]) == k), None)
            f = buch["fassungen"][0] if buch and buch["fassungen"] else None
            plaetze.append({"platz": i, "kennung": k, "name": name, "zustand": zustand, "anteil": f["anteil"] if f else 1.0,
                            "ende": (datetime.now(UTC) + timedelta(hours=i)).isoformat() if zustand != "fertig" else None})
        return plaetze

    def _liste(self) -> dict:
        rang = {p["kennung"]: p["platz"] for p in self._plaetze()}
        buecher = [dict(b, rang=rang.get(self.quelle.get(b["buch"], "")), quelle=self.quelle.get(b["buch"], ""), ende=None)
                   for b in self.buecher]
        return {"stand": datetime.now(UTC).isoformat(), "bibliothek": True, "buecher": buecher}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        pfad, methode = request.url.path, request.method
        inhalt = json.loads(request.content) if request.content else {}
        if pfad == "/api/v1/app":                                   # Lampe der Verbindung
            return httpx.Response(200, json={"name": "Fundus", "fassung": "Probe"})
        if pfad == "/api/v1/suche":                                 # Bedeutungssuche: hier ohne Treffer
            return httpx.Response(200, json={"nur_woertlich": False, "volltext": False, "nachbewertet": False, "treffer": []})
        if pfad == "/api/v1/zimbuecher" and methode == "GET":
            return httpx.Response(200, json=self._liste())
        if pfad == "/api/v1/einbettung/reihenfolge":
            if methode == "PUT":
                je = {k: (k, n, z) for k, n, z in self.reihe}
                self.reihe = [je[k] for k in inhalt["kennungen"] if k in je] + [r for r in self.reihe if r[0] not in inhalt["kennungen"]]
            return httpx.Response(200, json={"stand": datetime.now(UTC).isoformat(), "plaetze": self._plaetze()})
        teile = pfad.removeprefix("/api/v1/zimbuecher/").split("/")
        buch = next((b for b in self.buecher if b["buch"] == teile[0]), None)
        if buch is None:
            return httpx.Response(404, json={"detail": "Buch unbekannt"})
        if teile[1:] == ["vorschau"]:
            return httpx.Response(200, json=self._vorschau(buch, inhalt.get("zustand")))
        if not teile[1:] and methode == "PUT":
            if inhalt["zustand"] == "aus" and self.zeichen.pop(buch["buch"], None) != inhalt.get("bestaetigung"):
                return httpx.Response(409, json={"detail": "Ausschalten nur mit dem Zeichen aus der Vorschau"})
            self._setzen(buch, inhalt["zustand"])
            return httpx.Response(200, json=buch)
        return httpx.Response(404, json={"detail": "im Probebetrieb nicht nachgestellt"})

    def _vorschau(self, buch: dict, zustand: str) -> dict:
        f = buch["fassungen"][0] if buch["fassungen"] else None
        v = {"buch": buch["buch"], "titel": buch["titel"], "bisher": buch["zustand"], "zustand": zustand,
             "sammlung": (buch["ort"] or {}).get("sammlung_name", ""), "collection": (buch["ort"] or {}).get("collection", "")}
        if zustand == "aus":
            self.zeichen[buch["buch"]] = zeichen = f"z-{buch['buch']}"
            return v | {"folgen": ["Alle eingebetteten Abschnitte dieses Buchs werden im Fundus gelöscht.",
                                   "Die Suche nach Bedeutung findet hier nichts mehr. Volltext und Titel bleiben.",
                                   "Wieder einschalten heißt neu rechnen."],
                        "artikel": f["artikel"] if f else None, "abschnitte": f["eingebettet"] if f else 0,
                        "groesse_bytes": buch["groesse_bytes"], "rechenzeit_s": 720.0, "bestaetigung": zeichen,
                        "gilt_bis": (datetime.now(UTC) + timedelta(minutes=10)).isoformat()}
        if zustand == "an" and buch["zustand"] == "aus":
            return v | {"folgen": ["Der Fundus liest alle Artikel und bettet sie ein, danach findet die Suche nach Bedeutung auch hier.",
                                   "Das Buch kommt ans Ende der Reihe."],
                        "artikel": 23929, "abschnitte": 180000, "geschaetzt": True, "groesse_bytes": 740_000_000,
                        "rechenzeit_s": 4200.0, "frei_gb": 213.0}
        if zustand == "ruht" and buch["zustand"] == "aus":
            return v | {"moeglich": False, "grund": "Ruhen kann nur ein eingebettetes Buch; erst einschalten"}
        return v | {"folgen": ["Das Buch bleibt durchsuchbar, neue Fassungen kommen nicht mehr dazu."] if zustand == "ruht"
                    else ["Das Buch führt wieder zu und übernimmt neue Fassungen."]}

    def _setzen(self, buch: dict, zustand: str) -> None:
        buch["zustand"] = zustand
        if zustand == "aus":
            buch.update(fassungen=[], ort=None, groesse_bytes=None, form="")
            self.reihe = [r for r in self.reihe if r[0] != self.quelle.pop(buch["buch"], None)]
        elif buch["buch"] not in self.quelle:
            self.quelle[buch["buch"]] = k = f"q-{buch['buch']}"
            self.reihe.append((k, buch["titel"], "wartet"))
            buch.update(ort=_ort(buch["titel"], f"zim:{buch['buch']}/"), form="float16, dicht und wörtlich, mit Text",
                        fassungen=[_fassung(f"{buch['buch']}_2026-11", "laeuft", 23929, 0, 180000, 0)])
