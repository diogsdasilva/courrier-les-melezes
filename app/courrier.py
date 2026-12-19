"""Le courrier en cours : les PDF déposés et leur résultat, gardés par le serveur.

Ainsi, recharger la page (F5) ou fermer le navigateur ne perd rien : la page redemande la liste au serveur.
Les PDF sont dans le volume Docker « donnees », la liste dans la même base SQLite que le registre.
"""
import json
import re
import sqlite3
import threading
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import reglages as R

_verrou = threading.Lock()
IDENTIFIANT = re.compile(r"^[0-9a-f]{32}$")


def _dossier():
    d = Path(R.DOSSIER_DONNEES) / "pdf"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _base():
    Path(R.DOSSIER_DONNEES).mkdir(parents=True, exist_ok=True)
    base = sqlite3.connect(Path(R.DOSSIER_DONNEES) / "factures.sqlite", timeout=10)
    base.row_factory = sqlite3.Row
    base.execute("CREATE TABLE IF NOT EXISTS courrier (id TEXT PRIMARY KEY, ordre INTEGER, nom TEXT, depose_le TEXT, fiche TEXT)")
    return base


def ajouter(nom: str, octets: bytes, ordre: int) -> dict:
    ident = uuid.uuid4().hex
    (_dossier() / f"{ident}.pdf").write_bytes(octets)
    with _verrou, _base() as base:
        base.execute("INSERT INTO courrier VALUES (?,?,?,?,NULL)",
                     (ident, ordre, nom, datetime.now(ZoneInfo("Europe/Zurich")).isoformat(timespec="minutes")))
    return {"id": ident, "nom": nom}


def lister() -> list:
    with _verrou, _base() as base:
        return [{"id": r["id"], "nom": r["nom"], "fiche": json.loads(r["fiche"]) if r["fiche"] else None}
                for r in base.execute("SELECT * FROM courrier ORDER BY ordre")]


def lire(ident: str):
    """Renvoie (nom, octets du PDF), ou None si l'identifiant est inconnu ou mal formé."""
    if not IDENTIFIANT.match(ident or ""):
        return None
    with _verrou, _base() as base:
        r = base.execute("SELECT nom FROM courrier WHERE id = ?", (ident,)).fetchone()
    fichier = _dossier() / f"{ident}.pdf"
    return (r["nom"], fichier.read_bytes()) if r and fichier.exists() else None


def enregistrer_fiche(ident: str, fiche: dict):
    with _verrou, _base() as base:
        base.execute("UPDATE courrier SET fiche = ? WHERE id = ?", (json.dumps(fiche, ensure_ascii=False), ident))


def vider():
    with _verrou, _base() as base:
        base.execute("DELETE FROM courrier")
    for f in _dossier().glob("*.pdf"):
        f.unlink(missing_ok=True)
