"""Fichier de paiement pour la banque (norme suisse pain.001, version 2009 de l'ISO 20022 : pain.001.001.09).

À partir des QR-factures « ok » ou validées, il prépare un ordre de paiement groupé à importer dans l'e-banking.
La banque montre encore chaque paiement avant de l'exécuter : rien n'est payé sans validation dans l'e-banking.
"""
import uuid
from datetime import date, datetime
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from . import reglages as R
from .controles import iban_valide, proche, reference_valide


def montant(fiche):
    """Le montant à payer : celui du QR, sinon celui de la facture (QR sans montant)."""
    qr, d = fiche.get("qr") or {}, fiche.get("d") or {}
    return qr.get("montant") if qr.get("montant") is not None else d.get("montant_ttc")


def payable(fiche):
    """Une facture entre dans un fichier de paiement si elle est sûre, complète et pas encore payée."""
    qr = fiche.get("qr")
    if fiche.get("type") != "facture" or fiche.get("statut") not in ("ok", "validé") or not qr or fiche.get("paiement"):
        return None
    if not iban_valide(qr.get("iban")) or not reference_valide(qr.get("type_ref"), qr.get("reference")):
        return None
    m = montant(fiche)
    if m is None or m <= 0 or (qr.get("devise") or "CHF") not in ("CHF", "EUR"):
        return None
    return m


def _t(valeur, longueur=70):
    """Texte accepté par les banques suisses : jeu de caractères limité, longueur limitée."""
    s = "".join(c if c.isalnum() or c in " .,;:'+-/()?*[]{}\\`´~!\"#%&<>÷=@_$£àáâäçèéêëìíîïñòóôöùúûüýßÀÁÂÄÇÈÉÊËÌÍÎÏÒÓÔÖÙÚÛÜÑ" else " " for c in str(valeur or ""))
    return escape(" ".join(s.split())[:longueur])


def _adresse(qr):
    a = qr.get("adresse") or {}
    pays = _t(a.get("pays") or "CH", 2)
    if a.get("type") == "S":
        parties = [("StrtNm", a.get("ligne1")), ("BldgNb", a.get("ligne2")), ("PstCd", a.get("npa")), ("TwnNm", a.get("lieu"))]
        return "".join(f"<{b}>{_t(v, 35 if b == 'TwnNm' else 70)}</{b}>" for b, v in parties if v) + f"<Ctry>{pays}</Ctry>"
    lignes = [l for l in (a.get("ligne1"), a.get("ligne2")) if l]
    return f"<Ctry>{pays}</Ctry>" + "".join(f"<AdrLine>{_t(l)}</AdrLine>" for l in lignes)


def _communication(qr, fiche):
    if qr.get("type_ref") == "QRR":
        return f"<Strd><CdtrRefInf><Tp><CdOrPrtry><Prtry>QRR</Prtry></CdOrPrtry></Tp><Ref>{_t(qr['reference'], 27)}</Ref></CdtrRefInf></Strd>"
    if qr.get("type_ref") == "SCOR":
        return f"<Strd><CdtrRefInf><Tp><CdOrPrtry><Cd>SCOR</Cd></CdOrPrtry></Tp><Ref>{_t(qr['reference'], 25)}</Ref></CdtrRefInf></Strd>"
    texte = qr.get("message") or ("Facture " + ((fiche.get("d") or {}).get("numero") or fiche.get("nom", "")))
    return f"<Ustrd>{_t(texte, 140)}</Ustrd>"


def creer(fiches, execution: date | None = None) -> tuple[str, str]:
    """Renvoie (identifiant du fichier, contenu XML). fiches : uniquement des factures payables."""
    if not iban_valide(R.DEBITEUR_IBAN):
        raise ValueError("IBAN du compte de l'hôtel absent ou invalide : renseigner DEBITEUR_IBAN dans le fichier .env")
    maintenant = datetime.now(ZoneInfo("Europe/Zurich"))
    ident = "MELEZES-" + maintenant.strftime("%Y%m%d-%H%M%S")
    execution = execution or maintenant.date()
    total = round(sum(payable(f) for f in fiches), 2)
    transactions = []
    for i, f in enumerate(fiches, 1):
        qr, m = f["qr"], payable(f)
        transactions.append(
            f"<CdtTrfTxInf><PmtId><InstrId>{ident}-{i}</InstrId><EndToEndId>{uuid.uuid4().hex[:32]}</EndToEndId></PmtId>"
            f"<Amt><InstdAmt Ccy=\"{_t(qr.get('devise') or 'CHF', 3)}\">{m:.2f}</InstdAmt></Amt>"
            f"<Cdtr><Nm>{_t(qr.get('creancier'))}</Nm><PstlAdr>{_adresse(qr)}</PstlAdr></Cdtr>"
            f"<CdtrAcct><Id><IBAN>{_t(qr['iban'], 34)}</IBAN></Id></CdtrAcct>"
            f"<RmtInf>{_communication(qr, f)}</RmtInf></CdtTrfTxInf>")
    agent = f"<BICFI>{_t(R.DEBITEUR_BIC, 11)}</BICFI>" if R.DEBITEUR_BIC else "<Othr><Id>NOTPROVIDED</Id></Othr>"
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pain.001.001.09"><CstmrCdtTrfInitn>'
        f"<GrpHdr><MsgId>{ident}</MsgId><CreDtTm>{maintenant.isoformat(timespec='seconds')}</CreDtTm>"
        f"<NbOfTxs>{len(fiches)}</NbOfTxs><CtrlSum>{total:.2f}</CtrlSum><InitgPty><Nm>{_t(R.DEBITEUR_NOM)}</Nm></InitgPty></GrpHdr>"
        f"<PmtInf><PmtInfId>{ident}</PmtInfId><PmtMtd>TRF</PmtMtd><BtchBookg>true</BtchBookg>"
        f"<NbOfTxs>{len(fiches)}</NbOfTxs><CtrlSum>{total:.2f}</CtrlSum>"
        f"<ReqdExctnDt><Dt>{execution.isoformat()}</Dt></ReqdExctnDt>"
        f"<Dbtr><Nm>{_t(R.DEBITEUR_NOM)}</Nm></Dbtr><DbtrAcct><Id><IBAN>{R.DEBITEUR_IBAN}</IBAN></Id></DbtrAcct>"
        f"<DbtrAgt><FinInstnId>{agent}</FinInstnId></DbtrAgt>"
        + "".join(transactions) +
        "</PmtInf></CstmrCdtTrfInitn></Document>\n")
    return ident, xml


__all__ = ["creer", "payable", "montant", "proche"]
