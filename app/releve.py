"""Relève des PDF reçus par e-mail : chaque pièce jointe PDF d'un message non lu entre dans le courrier.

Fonctionne avec toute boîte IMAP (Infomaniak, Gmail avec mot de passe d'application...).
Microsoft 365 n'accepte plus les mots de passe en IMAP : il faudrait une connexion OAuth.
"""
import email
import imaplib
from email import policy
from pathlib import Path

from . import courrier
from . import reglages as R


def pieces_pdf(brut: bytes):
    """Les pièces jointes PDF d'un message : liste de (nom, octets). Tout le reste est ignoré."""
    message = email.message_from_bytes(brut, policy=policy.default)
    trouvees = []
    for partie in message.walk():
        nom = partie.get_filename() or ""
        if partie.get_content_type() not in ("application/pdf", "application/octet-stream") and not nom.lower().endswith(".pdf"):
            continue
        octets = partie.get_payload(decode=True) or b""
        if not octets.startswith(b"%PDF-") or len(octets) > R.TAILLE_MAX:
            continue
        nom = Path((nom or "piece-jointe.pdf").replace("\\", "/")).name[:120] or "piece-jointe.pdf"
        trouvees.append((nom if nom.lower().endswith(".pdf") else nom + ".pdf", octets))
    return trouvees


def relever(connexion=None) -> dict:
    """Lit les messages non lus, garde leurs PDF, puis les marque comme lus. Renvoie ce qui a été ajouté."""
    if not R.releve_active():
        raise RuntimeError("Relève des e-mails non configurée (IMAP_HOTE, IMAP_UTILISATEUR, IMAP_MOT_DE_PASSE)")
    boite = connexion or imaplib.IMAP4_SSL(R.IMAP_HOTE, R.IMAP_PORT, timeout=30)
    ajoutes = []
    try:
        if connexion is None:
            boite.login(R.IMAP_UTILISATEUR, R.IMAP_MOT_DE_PASSE)
        boite.select(R.IMAP_DOSSIER)
        _, ids = boite.search(None, "UNSEEN")
        deja = len(courrier.lister())
        for num in (ids[0].split() if ids and ids[0] else [])[:50]:
            _, data = boite.fetch(num, "(BODY.PEEK[])")
            brut = next((p[1] for p in data if isinstance(p, tuple)), b"")
            for nom, octets in pieces_pdf(brut):
                if deja + len(ajoutes) >= R.DOCUMENTS_MAX:
                    break
                ajoutes.append(courrier.ajouter(nom, octets, deja + len(ajoutes)))
            boite.store(num, "+FLAGS", "\\Seen")
    finally:
        try:
            boite.logout()
        except Exception:
            pass
    return {"ajoutes": ajoutes}
