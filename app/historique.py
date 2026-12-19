"""Registre des factures déjà traitées, pour reconnaître une facture reçue deux fois, même des jours plus tard.

Il est gardé dans une petite base SQLite, dans le volume Docker « donnees » : il survit à l'arrêt du conteneur.
"""
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import reglages as R
from .controles import chf, date_ch, simple

_verrou = threading.Lock()
_HEURE = ZoneInfo("Europe/Zurich")


def _base():
    Path(R.DOSSIER_DONNEES).mkdir(parents=True, exist_ok=True)
    base = sqlite3.connect(Path(R.DOSSIER_DONNEES) / "factures.sqlite")
    base.row_factory = sqlite3.Row
    base.execute("""CREATE TABLE IF NOT EXISTS factures (
        empreinte TEXT PRIMARY KEY, nom TEXT, fournisseur TEXT, numero TEXT, date TEXT,
        montant REAL, iban TEXT, reference TEXT, traitee_le TEXT)""")
    return base


def nombre():
    with _verrou, _base() as base:
        return base.execute("SELECT COUNT(*) FROM factures").fetchone()[0]


def vider():
    with _verrou, _base() as base:
        base.execute("DELETE FROM factures")


def _raisons(ancienne, empreinte, d, qr):
    """Ce qui fait penser que la nouvelle facture est la même que l'ancienne."""
    raisons = []
    if ancienne["empreinte"] == empreinte:
        return ["c'est exactement le même fichier"], True
    meme_fournisseur = d.get("fournisseur") and simple(d["fournisseur"]) == simple(ancienne["fournisseur"])
    meme_numero = meme_fournisseur and d.get("numero") and simple(d["numero"]) == simple(ancienne["numero"])
    meme_montant = d.get("montant_ttc") is not None and ancienne["montant"] is not None and abs(d["montant_ttc"] - ancienne["montant"]) < 0.01
    meme_reference = bool(qr and qr.get("reference") and qr["iban"] == ancienne["iban"] and qr["reference"] == ancienne["reference"])
    if meme_numero:
        raisons.append(f"même fournisseur et même numéro ({d['numero']})")
    if meme_reference:
        raisons.append("même compte et même référence de paiement dans le QR")
    if meme_fournisseur and d.get("montant_ttc") is not None and ancienne["montant"] is not None \
            and abs(d["montant_ttc"] - ancienne["montant"]) < 0.01 and d.get("date") and d["date"] == ancienne["date"]:
        raisons.append(f"même fournisseur, même montant ({chf(d['montant_ttc'])}) et même date ({date_ch(d['date'])})")
    # Certain : une référence de paiement QR ne sert qu'à une facture ; un même numéro avec le même montant non plus.
    # Seulement « même fournisseur, même montant, même date » peut être deux livraisons identiques : on fait vérifier.
    return raisons, meme_reference or (meme_numero and meme_montant)


def verifier_et_enregistrer(empreinte, nom, d, qr):
    """Compare la facture au registre, puis l'y ajoute. Renvoie les contrôles « doublon ».

    Un fichier déjà traité (même empreinte) est seulement remis à jour : le traiter à nouveau
    n'en fait pas un doublon. Le même fichier sous un autre nom en est un.
    """
    controles = []
    with _verrou, _base() as base:
        deja = base.execute("SELECT * FROM factures WHERE empreinte = ?", (empreinte,)).fetchone()
        for ancienne in base.execute("SELECT * FROM factures WHERE empreinte != ?", (empreinte,)):
            raisons, certain = _raisons(ancienne, empreinte, d, qr)
            if raisons:
                quand = datetime.fromisoformat(ancienne["traitee_le"]).strftime("%d.%m.%Y à %H:%M")
                controles.append({"nom": "Pas de doublon", "certain": certain,
                                  "probleme": f"{'Doublon de' if certain else 'Peut-être un doublon de'} {ancienne['nom']}, traitée le {quand}",
                                  "origine": "Registre des factures déjà traitées",
                                  "conseil": ("Même facture : " if certain else "Indices : ") + ", ".join(raisons) + "."
                                             + (" Elle est ignorée et ne sera pas payée." if certain else " Vérifier s'il s'agit de deux livraisons distinctes.")})
        if deja and deja["nom"] != nom:
            quand = datetime.fromisoformat(deja["traitee_le"]).strftime("%d.%m.%Y à %H:%M")
            controles.append({"nom": "Pas de doublon", "certain": True, "probleme": f"Doublon de {deja['nom']} : même fichier, reçu le {quand}",
                              "origine": "Registre des factures déjà traitées",
                              "conseil": "C'est exactement le même PDF. Il est ignoré et ne sera pas payé."})
        base.execute("""INSERT INTO factures VALUES (?,?,?,?,?,?,?,?,?)
            ON CONFLICT(empreinte) DO UPDATE SET fournisseur=excluded.fournisseur, numero=excluded.numero, date=excluded.date,
            montant=excluded.montant, iban=excluded.iban, reference=excluded.reference""",
                     (empreinte, nom, d.get("fournisseur"), d.get("numero"), d.get("date"), d.get("montant_ttc"),
                      (qr or {}).get("iban"), (qr or {}).get("reference"), datetime.now(_HEURE).isoformat(timespec="minutes")))
    return controles or [{"nom": "Pas de doublon", "probleme": None, "origine": None, "conseil": None}]


# ---------- Fournisseurs connus : le compte sur lequel chacun se fait habituellement payer ----------
# Un fournisseur connu qui demande soudain à être payé sur un autre compte : c'est la fraude la plus courante
# (faux changement de coordonnées bancaires). L'IBAN n'est appris qu'à partir d'une facture « ok » ou validée par une personne.

def _fournisseurs(base):
    base.execute("CREATE TABLE IF NOT EXISTS fournisseurs (cle TEXT PRIMARY KEY, nom TEXT, iban TEXT, depuis TEXT, factures INTEGER)")
    return base


def verifier_fournisseur(d, qr):
    if not (d and d.get("fournisseur") and qr and qr.get("iban")):
        return None
    with _verrou, _base() as base:
        connu = _fournisseurs(base).execute("SELECT * FROM fournisseurs WHERE cle = ?", (simple(d["fournisseur"]),)).fetchone()
    if not connu or connu["iban"] == qr["iban"]:
        return {"nom": "Le compte du fournisseur est le compte habituel", "probleme": None, "origine": None, "conseil": None}
    depuis = datetime.fromisoformat(connu["depuis"]).strftime("%d.%m.%Y")
    return {"nom": "Le compte du fournisseur est le compte habituel",
            "probleme": f"Nouveau compte pour {connu['nom']} : {qr['iban']} au lieu de {connu['iban']}",
            "origine": "Fournisseurs connus",
            "conseil": f"Compte connu depuis le {depuis} ({connu['factures']} facture{'s' if connu['factures'] > 1 else ''}). "
                       "Risque de fraude : appeler le fournisseur à un numéro déjà connu, pas celui de la facture, avant de payer."}


def apprendre_fournisseur(d, qr, remplacer=False):
    """Retient le compte d'un fournisseur. remplacer=True : une personne a confirmé le nouveau compte."""
    if not (d and d.get("fournisseur") and qr and qr.get("iban")):
        return
    cle, maintenant = simple(d["fournisseur"]), datetime.now(_HEURE).isoformat(timespec="minutes")
    with _verrou, _base() as base:
        connu = _fournisseurs(base).execute("SELECT * FROM fournisseurs WHERE cle = ?", (cle,)).fetchone()
        if not connu:
            base.execute("INSERT INTO fournisseurs VALUES (?,?,?,?,1)", (cle, d["fournisseur"], qr["iban"], maintenant))
        elif connu["iban"] == qr["iban"]:
            base.execute("UPDATE fournisseurs SET factures = factures + 1 WHERE cle = ?", (cle,))
        elif remplacer:
            base.execute("UPDATE fournisseurs SET iban = ?, depuis = ?, factures = 1 WHERE cle = ?", (qr["iban"], maintenant, cle))


def nombre_fournisseurs():
    with _verrou, _base() as base:
        return _fournisseurs(base).execute("SELECT COUNT(*) FROM fournisseurs").fetchone()[0]


def vider_fournisseurs():
    with _verrou, _base() as base:
        _fournisseurs(base).execute("DELETE FROM fournisseurs")
