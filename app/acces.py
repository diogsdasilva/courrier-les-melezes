"""Connexion par mot de passe, pour une application mise en ligne (VPS). Désactivée si MOT_DE_PASSE est vide.

La session est un jeton signé (HMAC) gardé dans un cookie HttpOnly : le navigateur ne peut pas le lire en JavaScript.
Après 5 mauvais mots de passe, l'adresse est bloquée 15 minutes.
"""
import hashlib
import hmac
import secrets
import time

from . import reglages as R

COOKIE = "melezes_session"
DUREE = 12 * 3600
_cle = secrets.token_bytes(32)  # nouvelle clé à chaque démarrage : redémarrer déconnecte tout le monde
_sel = secrets.token_bytes(16)
_empreinte = hashlib.scrypt(R.MOT_DE_PASSE.encode(), salt=_sel, n=2**14, r=8, p=1) if R.MOT_DE_PASSE else None
_echecs: dict[str, list[float]] = {}


def active():
    return _empreinte is not None


def bloque(adresse: str) -> bool:
    recents = [t for t in _echecs.get(adresse, []) if t > time.time() - 900]
    _echecs[adresse] = recents
    return len(recents) >= 5


def verifier_mot_de_passe(adresse: str, mot_de_passe: str) -> bool:
    essai = hashlib.scrypt((mot_de_passe or "").encode()[:200], salt=_sel, n=2**14, r=8, p=1)
    if hmac.compare_digest(essai, _empreinte):
        _echecs.pop(adresse, None)
        return True
    _echecs.setdefault(adresse, []).append(time.time())
    return False


def creer_jeton() -> str:
    fin = str(int(time.time()) + DUREE)
    return fin + "." + hmac.new(_cle, fin.encode(), hashlib.sha256).hexdigest()


def jeton_valide(jeton: str | None) -> bool:
    if not jeton or "." not in jeton:
        return False
    fin, signature = jeton.split(".", 1)
    attendu = hmac.new(_cle, fin.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature, attendu) and fin.isdigit() and int(fin) > time.time()
