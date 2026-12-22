"""Probebetrieb beim Entwickeln: Nachschlag mit nachgestellter Kellerwolke (wie in den Tests), damit sich die
Oberfläche ohne echte Konten entwickeln und prüfen lässt. Bücher aus `NACHSCHLAG_BUECHER_ORDNER`, Daten in
`NACHSCHLAG_DATEN` (Vorgabe: daten-probe/ im Repo, nie im Git).

Mit Anmeldung (wie ein Betrieb mit Kellerwolke): `NACHSCHLAG_ANMELDUNG=kellerwolke`, einmal einrichten (Adresse und
Schlüssel sind nur Platzhalter), anmelden mit Kennung `probe` und Passwort `probe`. Ohne diese Angabe beginnt ein frischer
Datenordner wie Nachschlag aus dem öffentlichen Repo ohne Anmeldung (WIKI-11); ein Datenordner, in dem schon eine
Kellerwolke eingetragen ist, bleibt mit Anmeldung.

    NACHSCHLAG_ANMELDUNG=kellerwolke NACHSCHLAG_BUECHER_ORDNER=/pfad/zu/zims .venv/bin/uvicorn probebetrieb:app --port 8711
    curl -X POST localhost:8711/api/v1/einrichtung -H 'Content-Type: application/json' \
         -d '{"kellerwolke_adresse": "http://kellerwolke.probe", "kellerwolke_schluessel": "kw_app_probe"}'
"""

import json
import os
from pathlib import Path

import httpx

from ablage_nachbau import Ablage
from fundus_nachbau import Fundus
from app.fassung import WURZEL
from app.main import app_bauen

KONTO = {"id": "1", "name": "probe", "rolle": "mitglied", "aktiv": True}
SITZUNG = "probe-sitzung"
#: Ablage der nachgestellten Kellerwolke (nur im Speicher, weg nach dem Neustart)
ABLAGE = Ablage()
#: Fundus mit Büchern und Reihenfolge (HELF-542); angebunden, sobald die Einstellung Fundus https://fundus.probe nennt
FUNDUS = Fundus()


def netz(request: httpx.Request) -> httpx.Response:
    return FUNDUS(request) if request.url.host == "fundus.probe" else kellerwolke(request)


def kellerwolke(request: httpx.Request) -> httpx.Response:
    pfad = request.url.path
    if pfad == "/api/v1/ablage/ich":
        return httpx.Response(200, json={"app": "Nachschlag", "konto": "probe", "rechte": []})
    if pfad == "/api/v1/auth/login":
        eingabe = json.loads(request.content)
        if (eingabe.get("kennung"), eingabe.get("passwort")) != ("probe", "probe"):
            return httpx.Response(401, json={"detail": "Anmeldung fehlgeschlagen"})
        return httpx.Response(200, json={"token": SITZUNG, "benutzer": KONTO})
    if pfad == "/api/v1/auth/status":
        ok = request.headers.get("x-kellerwolke-sitzung") == SITZUNG
        return httpx.Response(200, json={"angemeldet": ok, "benutzer": KONTO if ok else None})
    if pfad == "/api/v1/auth/logout":
        return httpx.Response(204)
    # Ablage für Dateien der App (etwa Bilder an Notizen)
    if (antwort := ABLAGE.antwort(request)) is not None:
        return antwort
    return httpx.Response(404, json={"detail": "im Probebetrieb nicht nachgestellt"})


daten = Path(os.environ.get("NACHSCHLAG_DATEN") or WURZEL / "daten-probe")
# der Bücherlader liest das echte Verzeichnis der Bücher (laden nur, was man im Probebetrieb abonniert)
app = app_bauen(daten, transport=httpx.MockTransport(netz), lader_transport=httpx.AsyncHTTPTransport())
