"""Préparation des tests : un faux service IA, un dossier de données vide, et un client de test."""
import os
import sys
from pathlib import Path

import pytest

ICI = Path(__file__).parent
sys.path.insert(0, str(ICI.parent))
sys.path.insert(0, str(ICI))
os.environ.update({"OPENAI_API_KEY": "CLE-TEST", "OPENAI_BASE_URL": "http://faux/v1", "INFOMANIAK_TOKEN": "JETON-TEST",
                   "INFOMANIAK_PRODUCT_ID": "115286", "INFOMANIAK_BASE_URL": "http://faux", "HOTES_AUTORISES": "localhost,127.0.0.1,testserver"})

PDF = ICI / "pdf"


@pytest.fixture
def client(tmp_path, monkeypatch):
    import httpx
    from fastapi.testclient import TestClient

    import faux_ia
    from app import ia, main
    from app import reglages as R
    monkeypatch.setattr(R, "DOSSIER_DONNEES", str(tmp_path))
    monkeypatch.setattr(ia, "_client", httpx.AsyncClient(transport=httpx.ASGITransport(app=faux_ia.app), base_url="http://faux"))
    with TestClient(main.app, headers={"X-Melezes": "1"}) as c:
        yield c


def deposer(client, chemin, nom=None, ordre=0):
    r = client.post("/api/documents", files={"fichier": (nom or Path(chemin).name, Path(chemin).read_bytes() if isinstance(chemin, Path) else chemin, "application/pdf")}, data={"ordre": ordre})
    return r


def traiter(client, ident, service="openai"):
    import json
    r = client.post("/api/traiter", data={"document": ident, "service": service})
    assert r.status_code == 200, r.text
    return json.loads(r.text.strip().splitlines()[-1])["fiche"]
