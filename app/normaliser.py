"""Remet la réponse du modèle dans la forme attendue, quoi qu'il ait renvoyé.

Un modèle peut oublier un champ, écrire « 1'234.50 » au lieu de 1234.5, ou renvoyer du texte à la place d'un nombre.
Sans ce nettoyage, un contrôle planterait ; avec, la valeur douteuse devient « absente » et le contrôle la signale.
"""
import re


def nombre(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if v == v and abs(v) < 1e12 else None  # rejette NaN et les valeurs absurdes
    if isinstance(v, str):
        s = re.sub(r"(CHF|EUR|Fr\.?|%)", "", v, flags=re.I).replace("'", "").replace("’", "").replace(" ", "").replace("\u202f", "")
        if re.fullmatch(r"-?\d+,\d{1,2}", s):
            s = s.replace(",", ".")
        try:
            return nombre(float(s.replace(",", "")))
        except ValueError:
            return None
    return None


def texte(v, longueur=200):
    if v is None or isinstance(v, (dict, list)):
        return None
    s = re.sub(r"[\x00-\x1f\x7f]", " ", str(v)).strip()
    return s[:longueur] or None


def date(v):
    s = texte(v, 30)
    if not s:
        return None
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", s)  # 07.12.2026 devient 2026-12-07
    return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}" if m else s


def facture(d):
    d = d if isinstance(d, dict) else {}
    jours = nombre(d.get("echeance_jours"))
    return {"fournisseur": texte(d.get("fournisseur")), "date": date(d.get("date")), "numero": texte(d.get("numero"), 60),
            "echeance_date": date(d.get("echeance_date")), "echeance_jours": int(jours) if jours is not None and 0 <= jours <= 365 else None,
            "devise": texte(d.get("devise"), 10), "montant_ht": nombre(d.get("montant_ht")), "tva": nombre(d.get("tva")),
            "montant_ttc": nombre(d.get("montant_ttc"))}


def offre(d):
    d = d if isinstance(d, dict) else {}
    lignes = [{"designation": texte(l.get("designation"), 300) or "", "quantite": nombre(l.get("quantite")),
               "prix_unitaire": nombre(l.get("prix_unitaire")), "prix_total": nombre(l.get("prix_total"))}
              for l in (d.get("lignes") if isinstance(d.get("lignes"), list) else []) if isinstance(l, dict)][:200]
    jours = nombre(d.get("validite_jours"))
    return {"fournisseur": texte(d.get("fournisseur")), "date": date(d.get("date")), "validite_date": date(d.get("validite_date")),
            "validite_jours": int(jours) if jours is not None and 0 <= jours <= 3650 else None, "devise": texte(d.get("devise"), 10),
            "lignes": lignes, "montant_ht": nombre(d.get("montant_ht")), "tva": nombre(d.get("tva")), "montant_ttc": nombre(d.get("montant_ttc"))}


def tri(r, types):
    r = r if isinstance(r, dict) else {}
    confiance = nombre(r.get("confiance"))
    confiance = confiance / 100 if confiance is not None and 1 < confiance <= 100 else confiance
    proba = [{"value": p.get("value"), "probability": nombre(p.get("probability")) or 0}
             for p in (r.get("probabilites") or []) if isinstance(p, dict) and p.get("value") in types]
    return {"type": r.get("type") if r.get("type") in types else None,
            "confiance": min(max(confiance or 0, 0), 1), "probabilites": proba}
