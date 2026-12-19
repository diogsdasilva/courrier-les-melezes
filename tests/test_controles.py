"""Les contrôles faits sans IA : ils doivent être justes à 100 %."""
from app import controles as C
from app import normaliser as N


def test_iban():
    assert C.iban_valide("CH4431999123000889012")
    assert not C.iban_valide("CH4431999123000889013")  # un chiffre changé
    assert not C.iban_valide("DE89370400440532013000")  # pas un IBAN suisse
    assert not C.iban_valide("")


def test_references():
    assert C.reference_valide("QRR", "210000000003139471430009017")
    assert not C.reference_valide("QRR", "210000000003139471430009018")
    assert C.reference_valide("SCOR", "RF18539007547034")
    assert not C.reference_valide("SCOR", "RF19539007547034")
    assert C.reference_valide("NON", "") and not C.reference_valide("NON", "123")


def test_arrondi_cinq_centimes():
    assert C.proche(100.00, 100.05) and not C.proche(100.00, 100.10)


def test_facture_juste():
    d = {"fournisseur": "Laiterie SA", "date": "2026-12-01", "numero": "1", "devise": "CHF", "montant_ht": 100.0, "tva": 8.1, "montant_ttc": 108.1}
    qr = {"iban": "CH4431999123000889012", "creancier": "Laiterie SA", "montant": 108.1, "devise": "CHF", "type_ref": "NON", "reference": ""}
    assert not [c for c in C.controler_facture(d, {"qr": qr, "texte": ""}) if c["probleme"]]


def test_facture_fraude_detectee():
    """Le texte imprimé annonce un autre compte que le QR : signe classique de fraude."""
    d = {"fournisseur": "Laiterie SA", "date": "2026-12-01", "numero": "1", "devise": "CHF", "montant_ht": 100.0, "tva": 8.1, "montant_ttc": 108.1}
    qr = {"iban": "CH4431999123000889012", "creancier": "Autre Société Sàrl", "montant": 108.1, "devise": "CHF", "type_ref": "NON", "reference": ""}
    problemes = [c for c in C.controler_facture(d, {"qr": qr, "texte": "Payer sur CH93 0076 2011 6238 5295 7"}) if c["probleme"]]
    noms = {c["nom"] for c in problemes}
    assert {"Le bénéficiaire du QR est le fournisseur", "Aucun autre IBAN n'est imprimé"} <= noms
    assert all(c["origine"] and c["conseil"] for c in problemes)


def test_normaliser_reponse_bancale():
    d = N.facture({"fournisseur": ["liste"], "montant_ttc": "CHF 2'954.35", "tva": "n/a", "date": "07.12.2026", "inconnu": 1})
    assert d == {"fournisseur": None, "date": "2026-12-07", "numero": None, "echeance_date": None, "echeance_jours": None,
                 "devise": None, "montant_ht": None, "tva": None, "montant_ttc": 2954.35}
    assert N.facture("pas un objet")["montant_ttc"] is None
    assert N.tri({"type": "facture", "confiance": "97"}, ["facture"])["confiance"] == 0.97
    assert N.tri({"type": "piège", "confiance": 1}, ["facture"])["type"] is None
    assert N.nombre(float("nan")) is None and N.nombre(True) is None
