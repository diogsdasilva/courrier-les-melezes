"""L'application de bout en bout, avec un faux service IA."""
from conftest import PDF, deposer, traiter

ATTENDU = {"01": "ok", "02": "ok", "03": "ok", "04": "à vérifier", "05": "à vérifier", "06": "ok", "07": "ok", "08": "ok"}


def test_les_8_documents_du_cours(client):
    for service in ("openai", "infomaniak"):
        client.delete("/api/historique"); client.delete("/api/documents")
        for i, f in enumerate(sorted(PDF.glob("*.pdf"))):
            ident = deposer(client, f, ordre=i).json()["id"]
            fiche = traiter(client, ident, service)
            assert fiche["statut"] == ATTENDU[f.name[:2]], (service, f.name, fiche["problemes"])
            assert all(e["origine"] and e["conseil"] for e in fiche["explications"])


def test_la_page_retrouve_tout_apres_rechargement(client):
    fichiers = sorted(PDF.glob("*.pdf"))[:3]
    ids = [deposer(client, f, ordre=i).json()["id"] for i, f in enumerate(fichiers)]
    traiter(client, ids[1])
    liste = client.get("/api/documents").json()
    assert [d["nom"] for d in liste] == [f.name for f in fichiers]
    assert liste[0]["fiche"] is None and liste[1]["fiche"]["statut"] == "ok"
    assert client.get(f"/api/documents/{ids[0]}/pdf").content == fichiers[0].read_bytes()


def test_doublons(client):
    f = PDF / "01-facture-laiterie.pdf"
    premier = traiter(client, deposer(client, f).json()["id"])
    assert premier["statut"] == "ok"
    assert traiter(client, deposer(client, f).json()["id"])["statut"] == "ok"  # même fichier, même nom : simple nouveau passage
    copie = traiter(client, deposer(client, f, nom="copie.pdf").json()["id"])
    assert copie["statut"] == "doublon" and "même fichier" in copie["problemes"][0]
    renvoi = traiter(client, deposer(client, f.read_bytes() + b"\n% renvoi\n", nom="renvoi.pdf").json()["id"])
    assert renvoi["statut"] == "doublon" and "même référence de paiement" in renvoi["explications"][0]["conseil"]
    client.delete("/api/historique")
    assert client.get("/api/historique").json() == {"factures": 0, "fournisseurs": 0}


def test_cle_jamais_envoyee_au_navigateur(client):
    texte = client.get("/api/config").text
    assert "CLE-TEST" not in texte and "JETON-TEST" not in texte


def test_erreur_du_service_ia_expliquee(client, monkeypatch):
    from app import reglages as R
    monkeypatch.setattr(R, "OPENAI_CLE", "MAUVAISE-CLE")
    fiche = traiter(client, deposer(client, PDF / "01-facture-laiterie.pdf").json()["id"])
    assert fiche["statut"] == "erreur" and "refusée" in fiche["problemes"][0]
