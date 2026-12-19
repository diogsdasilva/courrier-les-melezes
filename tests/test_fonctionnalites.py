"""Les fonctionnalités ajoutées : échéance, doublons certains ou probables, fournisseurs connus, validation,
correction, classement à la main, fichier de paiement, relève des e-mails, connexion."""
import hashlib
import json
import xml.etree.ElementTree as ET
from email.message import EmailMessage

from conftest import PDF, deposer, traiter
from test_securite import facture_pdf

LAITERIE = PDF / "01-facture-laiterie.pdf"


def decision(client, ident, action, **autres):
    return client.post(f"/api/documents/{ident}/decision", json={"action": action, "par": "Diogo Da Silva", **autres})


def test_echeance_calculee(client):
    fiche = traiter(client, deposer(client, LAITERIE).json()["id"])
    assert fiche["d"]["echeance_jours"] == 30 and fiche["d"]["echeance"] == "2026-12-31"
    electricien = traiter(client, deposer(client, PDF / "04-facture-electricien.pdf").json()["id"])
    assert electricien["d"]["echeance"] == electricien["d"]["date"]  # « à réception »


def test_doublon_probable_reste_a_verifier(client):
    traiter(client, deposer(client, LAITERIE).json()["id"])
    autre = facture_pdf(["Laiterie du Val-d'Illiez SA", "FACTURE", "Facture n° LV-2026-0999", "Date 01.12.2026",
                         "Total hors TVA 1'451.40", "TVA 8.1 % 117.55", "TOTAL À PAYER 1'568.95"], "Laiterie du Val-d'Illiez SA", "1568.95")
    fiche = traiter(client, deposer(client, autre, nom="autre-livraison.pdf").json()["id"])
    assert fiche["statut"] == "à vérifier"
    assert any(p.startswith("Peut-être un doublon") for p in fiche["problemes"])


def test_changement_de_compte_d_un_fournisseur_connu(client):
    assert traiter(client, deposer(client, LAITERIE).json()["id"])["statut"] == "ok"  # compte appris
    fraude = facture_pdf(["Laiterie du Val-d'Illiez SA", "FACTURE", "Facture n° LV-2026-0950", "Date 10.12.2026",
                          "Total hors TVA 100.00", "TVA 8.1 % 8.10", "TOTAL À PAYER 108.10"], "Laiterie du Val-d'Illiez SA", "108.10")
    ident = deposer(client, fraude, nom="laiterie-nouveau-compte.pdf").json()["id"]
    fiche = traiter(client, ident)
    assert fiche["statut"] == "à vérifier"
    alerte = next(e for e in fiche["explications"] if e["origine"] == "Fournisseurs connus")
    assert alerte["probleme"].startswith("Nouveau compte pour Laiterie") and "Risque de fraude" in alerte["conseil"]
    # Une personne confirme le nouveau compte : il devient le compte habituel
    assert decision(client, ident, "valider").json()["statut"] == "validé"
    encore = facture_pdf(["Laiterie du Val-d'Illiez SA", "FACTURE", "Facture n° LV-2026-0951", "Date 11.12.2026",
                          "Total hors TVA 200.00", "TVA 8.1 % 16.20", "TOTAL À PAYER 216.20"], "Laiterie du Val-d'Illiez SA", "216.20",
                         ref="21000000000313947143000902")
    assert traiter(client, deposer(client, encore, nom="laiterie-suite.pdf").json()["id"])["statut"] == "ok"


def test_valider_corriger_rouvrir(client):
    ident = deposer(client, PDF / "05-facture-menuiserie.pdf").json()["id"]
    assert traiter(client, ident)["statut"] == "à vérifier"
    assert client.post(f"/api/documents/{ident}/decision", json={"action": "valider"}).status_code == 400  # nom obligatoire
    valide = decision(client, ident, "valider").json()
    assert valide["statut"] == "validé" and valide["validation"]["par"] == "Diogo Da Silva"
    assert decision(client, ident, "rouvrir").json()["statut"] == "à vérifier"
    # Correction : le montant du QR devient celui de la facture, les contrôles sont refaits
    corrige = decision(client, ident, "corriger", d={"montant_ht": 2712.90, "tva": 219.75, "montant_ttc": 2932.65}).json()
    assert corrige["statut"] == "ok" and corrige["correction"]["par"] == "Diogo Da Silva"
    assert client.get("/api/documents").json()[0]["fiche"]["statut"] == "ok"  # gardé par le serveur
    assert decision(client, ident, "supprimer").status_code == 400


def test_classer_a_la_main(client, monkeypatch):
    ident = deposer(client, PDF / "06-offre-cuisine.pdf").json()["id"]
    r = client.post("/api/traiter", data={"document": ident, "service": "openai", "seuil": "1"})
    assert json.loads(r.text.strip().splitlines()[-1])["fiche"]["statut"] == "à trier à la main"
    r = client.post("/api/traiter", data={"document": ident, "service": "openai", "type_force": "offre"})
    fiche = json.loads(r.text.strip().splitlines()[-1])["fiche"]
    assert fiche["type"] == "offre" and fiche["classe_a_la_main"] and fiche["statut"] == "ok"
    assert client.post("/api/traiter", data={"document": ident, "service": "openai", "type_force": "virus"}).status_code == 400


def test_fichier_de_paiement(client, monkeypatch):
    from app import reglages as R
    ids = [deposer(client, PDF / f, ordre=i).json()["id"] for i, f in enumerate(["01-facture-laiterie.pdf", "02-facture-blanchisserie.pdf", "05-facture-menuiserie.pdf"])]
    for i in ids:
        traiter(client, i)
    assert client.post("/api/paiement", json={}).status_code == 400  # compte de l'hôtel pas configuré
    monkeypatch.setattr(R, "DEBITEUR_IBAN", "CH9300762011623852957")
    apercu = client.get("/api/paiement").json()
    assert [f["nom"] for f in apercu["factures"]] == ["01-facture-laiterie.pdf", "02-facture-blanchisserie.pdf"]  # la 05 est à vérifier
    assert apercu["total"] == 4641.15
    r = client.post("/api/paiement", json={})
    ns = {"p": "urn:iso:std:iso:20022:tech:xsd:pain.001.001.09"}
    racine = ET.fromstring(r.content)
    assert racine.find(".//p:GrpHdr/p:NbOfTxs", ns).text == "2" and racine.find(".//p:GrpHdr/p:CtrlSum", ns).text == "4641.15"
    assert [e.text for e in racine.findall(".//p:CdtrAcct/p:Id/p:IBAN", ns)] == [json.loads(client.get("/api/documents").text)[0]["fiche"]["qr"]["iban"],
                                                                               json.loads(client.get("/api/documents").text)[1]["fiche"]["qr"]["iban"]]
    assert "attachment" in r.headers["content-disposition"]
    assert client.post("/api/paiement", json={}).status_code == 400  # jamais deux fois la même facture


def test_releve_des_emails(client, monkeypatch):
    from app import reglages as R
    from app import releve
    message = EmailMessage()
    message["Subject"] = "Facture"
    message.set_content("Voir la facture jointe")
    message.add_attachment(LAITERIE.read_bytes(), maintype="application", subtype="pdf", filename="../../facture-laiterie.pdf")
    message.add_attachment(b"MZ programme", maintype="application", subtype="octet-stream", filename="facture.pdf.exe")
    message.add_attachment(b"pas un pdf", maintype="application", subtype="pdf", filename="faux.pdf")
    lus = []

    class FausseBoite:
        def __init__(self, *a, **k): pass
        def login(self, *a): pass
        def select(self, *a): pass
        def search(self, *a): return "OK", [b"1"]
        def fetch(self, *a): return "OK", [(b"1", message.as_bytes())]
        def store(self, num, *a): lus.append(num)
        def logout(self): pass

    assert client.post("/api/releve").status_code == 400  # pas configurée
    monkeypatch.setattr(R, "IMAP_HOTE", "mail.example"); monkeypatch.setattr(R, "IMAP_UTILISATEUR", "courrier@example")
    monkeypatch.setattr(R, "IMAP_MOT_DE_PASSE", "x"); monkeypatch.setattr(releve.imaplib, "IMAP4_SSL", FausseBoite)
    ajoutes = client.post("/api/releve").json()["ajoutes"]
    assert [a["nom"] for a in ajoutes] == ["facture-laiterie.pdf"] and lus == [b"1"]
    assert traiter(client, ajoutes[0]["id"])["statut"] == "ok"


def test_connexion_par_mot_de_passe(client, monkeypatch):
    from fastapi.testclient import TestClient
    from app import acces
    monkeypatch.setattr(acces, "_empreinte", hashlib.scrypt(b"Melezes-2026", salt=acces._sel, n=2**14, r=8, p=1))
    monkeypatch.setattr(acces, "_echecs", {})
    visiteur = TestClient(client.app, headers={"X-Melezes": "1"})
    assert visiteur.get("/api/documents").status_code == 401
    assert "Mot de passe" in visiteur.get("/").text and "Courrier entrant. Connexion" in visiteur.get("/").text
    assert visiteur.post("/api/connexion", json={"mot_de_passe": "faux"}).status_code == 401
    assert "melezes_session" not in visiteur.cookies
    r = visiteur.post("/api/connexion", json={"mot_de_passe": "Melezes-2026"})
    assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower() and "samesite=strict" in r.headers["set-cookie"].lower()
    assert visiteur.get("/api/documents").status_code == 200
    faux_cookie = TestClient(client.app, cookies={"melezes_session": "9999999999.abc"})
    assert faux_cookie.get("/api/documents").status_code == 401
    for _ in range(5):  # une connexion réussie remet le compteur à zéro
        visiteur.post("/api/connexion", json={"mot_de_passe": "faux"})
    assert visiteur.post("/api/connexion", json={"mot_de_passe": "Melezes-2026"}).status_code == 429  # bloqué après 5 essais


def test_retraiter_ne_rend_pas_payable_deux_fois(client, monkeypatch):
    from app import reglages as R
    monkeypatch.setattr(R, "DEBITEUR_IBAN", "CH9300762011623852957")
    ident = deposer(client, LAITERIE).json()["id"]
    traiter(client, ident)
    assert client.post("/api/paiement", json={}).status_code == 200
    assert traiter(client, ident)["paiement"]["fichier"].startswith("MELEZES-")
    assert client.get("/api/paiement").json()["factures"] == []
