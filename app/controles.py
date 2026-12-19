"""Les contrôles, calculés par le programme et jamais par l'IA."""
import re
import unicodedata
from datetime import date, timedelta


def _modulo97(s):
    r = 0
    for c in s[4:] + s[:4]:
        v = int(c, 36)
        r = (r * (100 if v > 9 else 10) + v) % 97
    return r == 1


def iban_valide(s):
    return bool(re.fullmatch(r"(CH|LI)\d{2}[0-9A-Z]{17}", s or "")) and _modulo97(s)


def reference_valide(type_ref, ref):
    if type_ref == "NON":
        return ref == ""
    if type_ref == "SCOR":
        return bool(re.fullmatch(r"RF\d{2}[0-9A-Z]{1,21}", ref)) and _modulo97(ref)
    if type_ref != "QRR" or not re.fullmatch(r"\d{27}", ref):
        return False
    table, report = [0, 9, 4, 6, 8, 2, 7, 1, 3, 5], 0
    for c in ref[:26]:
        report = table[(report + int(c)) % 10]
    return (10 - report) % 10 == int(ref[26])


def proche(a, b):
    return abs(a - b) < 0.051  # arrondi aux 5 centimes


def simple(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def date_valide(s):
    try:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", s or "")) and date.fromisoformat(s) is not None
    except ValueError:
        return False


def chf(n):
    return "" if n is None else f"{n:,.2f}".replace(",", "'")


def meme_nom(a, b):
    mots = lambda s: [m for m in simple(s).split() if len(m) > 2 and m not in ("sarl", "gmbh", "fils")]
    B = mots(b)
    return not B or any(m in B for m in mots(a))


# Origine de chaque problème : d'où vient le doute, pour savoir quoi vérifier
QR, MODELE, CALCUL = "QR-facture", "Lecture par le modèle", "Calcul du programme"


def regle(nom, probleme, origine=None, conseil=None):
    probleme = probleme or None
    return {"nom": nom, "probleme": probleme, "origine": origine if probleme else None, "conseil": conseil if probleme else None}


def date_ch(s):
    return ".".join(reversed(s.split("-"))) if s else ""


def controler_facture(d, doc):
    qr, c = doc["qr"], []
    noms = [("fournisseur", "Fournisseur"), ("date", "Date"), ("numero", "Numéro"), ("montant_ht", "Montant HT"), ("tva", "TVA"), ("montant_ttc", "Montant TTC")]
    manque = [nom for cle, nom in noms if d.get(cle) in (None, "")]
    c.append(regle("Tous les champs sont remplis", manque and "Introuvable sur la facture : " + ", ".join(manque), MODELE,
                   "Chercher l'information sur le PDF. Si elle n'est pas imprimée, demander une facture complète au fournisseur."))
    if d.get("date"):
        c.append(regle("La date est valable", "Date illisible" if not date_valide(d["date"]) else d["date"] > date.today().isoformat() and f"Date dans le futur : {date_ch(d['date'])}",
                       MODELE, "Contrôler la date imprimée sur la facture."))
    if None not in (d.get("montant_ht"), d.get("tva"), d.get("montant_ttc")):
        somme = d["montant_ht"] + d["tva"]
        c.append(regle("HT + TVA = TTC", not proche(somme, d["montant_ttc"]) and f"HT + TVA donne {chf(somme)}, la facture affiche {chf(d['montant_ttc'])}", CALCUL,
                       "Refaire l'addition sur le PDF : soit le fournisseur s'est trompé, soit un montant a été mal lu."))
    c.append(regle("Un QR-facture est lisible", not qr and "Aucun QR-facture trouvé sur le document", QR,
                   "Vérifier s'il y a un bulletin de paiement. Sinon, payer avec l'IBAN imprimé après l'avoir confirmé, ou demander une QR-facture."))
    if not qr:
        return c
    c.append(regle("L'IBAN du QR est valide", not iban_valide(qr["iban"]) and f"L'IBAN du QR n'est pas valable : {qr['iban']}", QR,
                   "Ne pas payer avant d'avoir confirmé l'IBAN avec le fournisseur par téléphone."))
    c.append(regle("La référence du QR est valide", not reference_valide(qr["type_ref"], qr["reference"]) and "La référence de paiement du QR n'est pas valable", QR,
                   "Demander la bonne référence au fournisseur, sinon le paiement risque de ne pas être attribué."))
    if qr["montant"] is None:
        c.append(regle("Le montant du QR est celui de la facture", "Le QR-facture ne contient pas de montant", QR,
                       f"Saisir à la main le montant de la facture{' (' + chf(d['montant_ttc']) + ')' if d.get('montant_ttc') is not None else ''} au moment du paiement."))
    else:
        ecart = d.get("montant_ttc") is not None and not proche(qr["montant"], d["montant_ttc"])
        c.append(regle("Le montant du QR est celui de la facture", ecart and f"Le QR demande {chf(qr['montant'])}, la facture affiche {chf(d['montant_ttc'])} (écart de {chf(abs(qr['montant'] - d['montant_ttc']))})",
                       QR, "Demander au fournisseur quel montant est juste avant de payer."))
    if d.get("devise"):
        c.append(regle("La devise est la même", simple(d["devise"]).replace("fr", "chf") != simple(qr["devise"]) and f"Le QR est en {qr['devise']}, la facture en {d['devise']}", QR,
                       "Vérifier la devise avec le fournisseur."))
    if d.get("fournisseur"):
        c.append(regle("Le bénéficiaire du QR est le fournisseur", not meme_nom(d["fournisseur"], qr["creancier"]) and f"Le QR paie « {qr['creancier']} », pas « {d['fournisseur']} »", QR,
                       "Risque de fraude : confirmer le bénéficiaire avec le fournisseur par téléphone, à un numéro connu."))
    ibans = [re.sub(r"\s", "", i) for i in re.findall(r"\b(?:CH|LI)\d{2}(?:\s*[0-9A-Z]){17}", doc["texte"])]
    autre = next((i for i in ibans if i != qr["iban"]), None)
    c.append(regle("Aucun autre IBAN n'est imprimé", autre and f"Un autre IBAN est imprimé sur la facture : {autre}", "Texte du PDF",
                   "Risque de fraude : confirmer le bon compte avec le fournisseur par téléphone, à un numéro connu."))
    return c


def echeance(d):
    """Date à laquelle la facture doit être payée : la date écrite, sinon la date de facture + le délai."""
    if date_valide(d.get("echeance_date")):
        return d["echeance_date"]
    if d.get("echeance_jours") is None or not date_valide(d.get("date")):
        return None
    return (date.fromisoformat(d["date"]) + timedelta(days=d["echeance_jours"])).isoformat()


def fin_validite(d):
    if d.get("validite_date"):
        return d["validite_date"]
    if d.get("validite_jours") is None or not date_valide(d.get("date")):
        return None
    return (date.fromisoformat(d["date"]) + timedelta(days=d["validite_jours"])).isoformat()


def controler_offre(d):
    c, fin, lignes = [], fin_validite(d), d.get("lignes") or []
    manque = [nom for cle, nom in [("fournisseur", "Fournisseur"), ("date", "Date")] if not d.get(cle)]
    c.append(regle("Fournisseur et date sont remplis", "Introuvable sur l'offre : " + ", ".join(manque) if manque else not date_valide(d["date"]) and "Date illisible",
                   MODELE, "Chercher l'information sur le PDF."))
    if not fin:
        c.append(regle("L'offre est encore valable", "Aucune durée de validité trouvée sur l'offre", MODELE, "Demander au fournisseur jusqu'à quand l'offre est valable."))
    elif not date_valide(fin):
        c.append(regle("L'offre est encore valable", "Durée de validité illisible", MODELE, "Lire la validité sur le PDF."))
    else:
        c.append(regle("L'offre est encore valable", fin < date.today().isoformat() and f"L'offre n'est plus valable depuis le {date_ch(fin)}", CALCUL, "Demander une offre à jour au fournisseur."))
    fausses = []
    for i, l in enumerate(lignes, 1):
        if l.get("quantite") is None or (l.get("prix_unitaire") is None and l.get("prix_total") is None):
            fausses.append(f"ligne {i}, quantité ou prix introuvable")
        elif l.get("prix_unitaire") is not None and l.get("prix_total") is not None and not proche(l["quantite"] * l["prix_unitaire"], l["prix_total"]):
            fausses.append(f"ligne {i}, {l['quantite']} × {chf(l['prix_unitaire'])} = {chf(l['quantite'] * l['prix_unitaire'])}, pas {chf(l['prix_total'])}")
    c.append(regle("Quantité × prix = total, à chaque ligne", "Aucune ligne trouvée sur l'offre" if not lignes else fausses and "Calcul faux : " + " ; ".join(fausses),
                   MODELE if not lignes else CALCUL, "Comparer ces lignes avec le PDF : erreur du fournisseur ou ligne mal lue."))
    totaux = [t for t in (d.get("montant_ht"), d.get("montant_ttc")) if t is not None]
    somme = sum(l["prix_total"] if l.get("prix_total") is not None else (l.get("quantite") or 0) * (l.get("prix_unitaire") or 0) for l in lignes)
    if lignes and totaux:
        c.append(regle("La somme des lignes est le total", not any(proche(t, somme) for t in totaux) and f"Les lignes donnent {chf(somme)}, le total affiché est {chf(totaux[0])}", CALCUL,
                       "Une ligne a peut-être été mal lue ou oubliée : comparer avec le PDF."))
    if None not in (d.get("montant_ht"), d.get("tva"), d.get("montant_ttc")):
        c.append(regle("HT + TVA = TTC", not proche(d["montant_ht"] + d["tva"], d["montant_ttc"]) and f"HT + TVA donne {chf(d['montant_ht'] + d['tva'])}, l'offre affiche {chf(d['montant_ttc'])}", CALCUL,
                       "Refaire l'addition sur le PDF."))
    return c
