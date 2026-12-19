"""Le back-end : garde le courrier déposé, lit chaque PDF, l'envoie à l'IA, le contrôle et renvoie chaque étape au front."""
import asyncio
import contextlib
import hashlib
import json
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import acces, controles, courrier, historique, ia, normaliser, paiement, pdf, releve
from . import reglages as R
from .demandes import DEMANDE_FACTURE, DEMANDE_OFFRE, DEMANDE_TRI, SCHEMA_FACTURE, SCHEMA_OFFRE, TYPES

STATIQUE = Path(__file__).resolve().parent.parent / "static"
VALEURS_TYPES = [t["value"] for t in TYPES]
TEXTE_MAX = 60_000  # caractères envoyés au modèle : au-delà, le coût grimpe sans rien apporter
HEURE = ZoneInfo("Europe/Zurich")
# Ce qu'on peut ouvrir sans être connecté : la page de connexion et ce dont elle a besoin
LIBRES = {"/sante", "/connexion.js", "/api/connexion", "/favicon.svg"}


def journal(message):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), message, flush=True)


@contextlib.asynccontextmanager
async def demarrage(_):
    tache = asyncio.create_task(releve_reguliere()) if R.releve_active() and R.RELEVE_MINUTES > 0 else None
    yield
    if tache:
        tache.cancel()


app = FastAPI(title="Les Mélèzes, courrier entrant", docs_url=None, redoc_url=None, openapi_url=None, lifespan=demarrage)


@app.middleware("http")
async def protections(requete: Request, suivant):
    chemin = requete.url.path
    # Toute modification exige l'en-tête X-Melezes. Un autre site ne peut pas l'ajouter sans l'accord du serveur (CORS),
    # ce qui l'empêche de dépenser le crédit IA ou de vider les données depuis le navigateur de l'utilisateur.
    if requete.method not in ("GET", "HEAD") and requete.headers.get("x-melezes") != "1":
        return JSONResponse({"detail": "Requête refusée"}, status_code=403)
    # Connexion par mot de passe (si MOT_DE_PASSE est défini) : sans session valable, seule la page de connexion répond
    if acces.active() and chemin not in LIBRES and not chemin.startswith("/vendor/") and not acces.jeton_valide(requete.cookies.get(acces.COOKIE)):
        r = JSONResponse({"detail": "Connexion nécessaire"}, status_code=401) if chemin.startswith("/api/") else FileResponse(STATIQUE / "connexion.html")
    else:
        r = await suivant(requete)
    r.headers.update({
        "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
        "Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Resource-Policy": "same-origin",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
        "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; worker-src 'self' blob:; "
                                   "script-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})
    # L'API n'est jamais gardée en cache ; la page et ses scripts sont toujours redemandés (pas d'ancienne version après une mise à jour)
    if chemin.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    elif not chemin.startswith("/vendor/"):
        r.headers["Cache-Control"] = "no-cache"
    return r


# Ajouté après le middleware ci-dessus, il s'exécute avant lui : un nom d'hôte inconnu est refusé d'emblée
app.add_middleware(TrustedHostMiddleware, allowed_hosts=R.HOTES)


@app.get("/sante")
def sante():
    return {"ok": True, "services": [s["id"] for s in R.services()]}


@app.get("/api/config")
def config():
    return {"factures": historique.nombre(), "fournisseurs": historique.nombre_fournisseurs(), "services": R.services(), "seuil": R.SEUIL,
            "connexion": acces.active(), "releve": R.releve_active(), "paiement": controles.iban_valide(R.DEBITEUR_IBAN),
            "debiteur": R.DEBITEUR_NOM,
            "demandes": {"tri": DEMANDE_TRI, "types": TYPES, "facture": DEMANDE_FACTURE, "offre": DEMANDE_OFFRE}}


# ---------- Connexion ----------

@app.post("/api/connexion")
async def connexion(requete: Request, donnees: dict = Body(...)):
    if not acces.active():
        return {"ok": True}
    adresse = requete.client.host if requete.client else "?"
    if acces.bloque(adresse):
        raise HTTPException(429, "Trop d'essais : réessayer dans 15 minutes")
    if not acces.verifier_mot_de_passe(adresse, str(donnees.get("mot_de_passe", ""))):
        await asyncio.sleep(1)  # ralentit les essais en série
        journal(f"Connexion refusée depuis {adresse}")
        raise HTTPException(401, "Mot de passe incorrect")
    r = JSONResponse({"ok": True})
    r.set_cookie(acces.COOKIE, acces.creer_jeton(), max_age=acces.DUREE, httponly=True, samesite="strict", secure=R.COOKIE_SECURISE)
    return r


@app.post("/api/deconnexion")
def deconnexion():
    r = JSONResponse({"ok": True})
    r.delete_cookie(acces.COOKIE)
    return r


# ---------- Registres : factures déjà traitées (doublons) et fournisseurs connus ----------

@app.get("/api/historique")
def nombre_factures():
    return {"factures": historique.nombre(), "fournisseurs": historique.nombre_fournisseurs()}


@app.delete("/api/historique")
def vider_historique():
    historique.vider()
    historique.vider_fournisseurs()
    journal("Registres des doublons et des fournisseurs vidés")
    return {"factures": 0, "fournisseurs": 0}


# ---------- Courrier en cours : gardé par le serveur pour survivre au rechargement de la page ----------

@app.get("/api/documents")
def lister_documents():
    return courrier.lister()


@app.post("/api/documents")
async def deposer(fichier: UploadFile = File(...), ordre: int = Form(0)):
    octets = await fichier.read(R.TAILLE_MAX + 1)
    if len(octets) > R.TAILLE_MAX:
        raise HTTPException(413, f"Fichier trop volumineux (maximum {R.TAILLE_MAX // 1024 // 1024} Mo)")
    if not octets.startswith(b"%PDF-"):
        raise HTTPException(415, "Ce fichier n'est pas un PDF")
    if len(courrier.lister()) >= R.DOCUMENTS_MAX:
        raise HTTPException(409, f"Le courrier en cours contient déjà {R.DOCUMENTS_MAX} documents")
    nom = Path((fichier.filename or "document.pdf").replace("\\", "/")).name[:120] or "document.pdf"
    return await asyncio.to_thread(courrier.ajouter, nom, octets, max(0, min(ordre, 10_000)))


@app.get("/api/documents/{ident}/pdf")
def telecharger(ident: str):
    trouve = courrier.lire(ident)
    if not trouve:
        raise HTTPException(404, "Document introuvable")
    return Response(trouve[1], media_type="application/pdf", headers={"Content-Disposition": "inline; filename=document.pdf"})


@app.delete("/api/documents")
def vider_courrier():
    courrier.vider()
    return {"documents": 0}


# ---------- Relève des e-mails ----------

@app.post("/api/releve")
async def relever_maintenant():
    if not R.releve_active():
        raise HTTPException(400, "Relève des e-mails non configurée dans le fichier .env")
    try:
        resultat = await asyncio.to_thread(releve.relever)
    except Exception as e:
        journal(f"Relève des e-mails impossible : {type(e).__name__}: {e}")
        raise HTTPException(502, "La boîte e-mail ne répond pas ou refuse la connexion : vérifier IMAP_* dans le fichier .env") from e
    journal(f"Relève des e-mails : {len(resultat['ajoutes'])} PDF ajoutés")
    return resultat


async def releve_reguliere():
    while True:
        await asyncio.sleep(R.RELEVE_MINUTES * 60)
        with contextlib.suppress(Exception):
            n = len((await asyncio.to_thread(releve.relever))["ajoutes"])
            if n:
                journal(f"Relève automatique : {n} PDF ajoutés")


# ---------- Contrôles et statut ----------

def statut_de(liste):
    """Le statut vient des contrôles, jamais de l'IA. Un doublon certain est ignoré : il ne sera pas payé."""
    if any(c.get("certain") and c.get("probleme") for c in liste):
        return "doublon"
    return "à vérifier" if any(c.get("probleme") for c in liste) else "ok"


def controler(type_doc, d, doc, octets, nom):
    """Tous les contrôles d'un document, y compris les registres (doublons, fournisseurs connus)."""
    if type_doc == "facture":
        liste = controles.controler_facture(d, doc)
        liste += historique.verifier_et_enregistrer(hashlib.sha256(octets).hexdigest(), nom, d, doc["qr"])
        compte = historique.verifier_fournisseur(d, doc["qr"])
        return liste + ([compte] if compte else [])
    if type_doc == "offre":
        return controles.controler_offre(d)
    return []


def resumer(fiche):
    """Remplit problèmes, explications et statut à partir des contrôles."""
    fiche["problemes"] = [c["probleme"] for c in fiche["controles"] if c["probleme"]]
    fiche["explications"] = [{k: c[k] for k in ("probleme", "origine", "conseil")} for c in fiche["controles"] if c["probleme"]]
    fiche["statut_calcule"] = statut_de(fiche["controles"])
    fiche["statut"] = "validé" if fiche.get("validation") and fiche["statut_calcule"] != "doublon" else fiche["statut_calcule"]
    return fiche


def completer(type_doc, d):
    if type_doc == "facture":
        d["echeance"] = controles.echeance(d)
    elif type_doc == "offre":
        d["validite_fin"] = controles.fin_validite(d)
    return d


# ---------- Le pipeline ----------

def _ligne(objet):
    return (json.dumps(objet, ensure_ascii=False) + "\n").encode()


@app.post("/api/traiter")
async def traiter(document: str = Form(...), service: str = Form(...), seuil: float = Form(None), garder: bool = Form(True),
                  type_force: str = Form(None)):
    if service not in {s["id"] for s in R.services()}:
        raise HTTPException(400, "Service IA non configuré sur le serveur")
    if type_force is not None and type_force not in VALEURS_TYPES:
        raise HTTPException(400, "Type inconnu")
    trouve = await asyncio.to_thread(courrier.lire, document)
    if not trouve:
        raise HTTPException(404, "Document introuvable : rechargez la page")
    nom, octets = trouve
    seuil = R.SEUIL if seuil is None or seuil != seuil else min(max(seuil, 0.0), 1.0)
    debut_total = time.perf_counter()

    ancienne = next((d["fiche"] or {} for d in courrier.lister() if d["id"] == document), {})

    async def etapes():
        fiche = {"nom": nom, "service": service, "controles": [], "problemes": [], "explications": [], "temps": {}}

        def fin(f):
            f["temps"]["total"] = time.perf_counter() - debut_total
            if ancienne.get("paiement"):  # une facture déjà dans un fichier de paiement le reste : jamais payée deux fois
                f["paiement"] = ancienne["paiement"]
            if garder:  # les tests de stabilité ne remplacent pas le résultat affiché dans le tableau
                courrier.enregistrer_fiche(document, f)
            journal(f"{nom} : {f['statut']} ({service}, {f['temps']['total']:.1f} s)")
            return _ligne({"fiche": f})

        def bloque(statut, probleme, origine, conseil, **autres):
            return fin({**fiche, **autres, "statut": statut, "problemes": [probleme],
                        "explications": [{"probleme": probleme, "origine": origine, "conseil": conseil}]})
        try:
            # 1. Ouvrir : texte et QR-facture, sans IA
            yield _ligne({"etape": 1})
            doc = await asyncio.to_thread(pdf.ouvrir, octets, R.PAGES_MAX)
            fiche["qr"] = doc["qr"]
            yield _ligne({"etape": 1, "qr": doc["qr"]})
            if doc["sans_texte"]:
                if service != "openai":
                    yield bloque("à trier à la main", "Le PDF ne contient pas de texte : c'est un scan", "Lecture du PDF",
                                 "Infomaniak ne lit que le texte. Traiter ce document avec OpenAI, qui lit l'image, ou le classer à la main.", type=None)
                    return
                doc["texte"] = await ia.transcrire(nom, octets)
                fiche["transcrit"] = True
            # 2. Trier (ou type choisi par une personne : pas d'appel à l'IA)
            debut = time.perf_counter()
            if type_force:
                tri = {"type": type_force, "confiance": 1, "probabilites": [], "classe_a_la_main": True}
            else:
                tri = normaliser.tri(await ia.trier(service, doc["texte"][:TEXTE_MAX]), VALEURS_TYPES)
            fiche["temps"]["tri"] = time.perf_counter() - debut
            fiche.update(tri)
            if not tri["type"] or tri["confiance"] < seuil:
                hesite = sorted(tri["probabilites"], key=lambda p: -p["probability"])[:2]
                detail = ", ".join(f"{p['value']} {round(p['probability'] * 100)} %" for p in hesite) or f"{tri['type'] or 'aucun type'} {round(tri['confiance'] * 100)} %"
                yield bloque("à trier à la main", f"Le modèle hésite sur le type du document ({detail})", "Tri par le modèle",
                             f"Il faut au moins {round(seuil * 100)} % de confiance. Choisir le type dans le panneau de droite.", type=None)
                return
            # 3. Extraire
            d = None
            if tri["type"] != "autre":
                yield _ligne({"etape": 2, "type": tri["type"]})
                debut = time.perf_counter()
                facture = tri["type"] == "facture"
                brut = await ia.extraire(service, nom, octets, doc["texte"][:TEXTE_MAX], DEMANDE_FACTURE if facture else DEMANDE_OFFRE, SCHEMA_FACTURE if facture else SCHEMA_OFFRE)
                d = completer(tri["type"], normaliser.facture(brut) if facture else normaliser.offre(brut))
                fiche["temps"]["extraction"] = time.perf_counter() - debut
            # 4. Contrôler
            yield _ligne({"etape": 3})
            fiche["d"] = d
            fiche["controles"] = await asyncio.to_thread(controler, tri["type"], d, doc, octets, nom)
            resumer(fiche)
            if fiche["statut"] == "ok" and tri["type"] == "facture":
                await asyncio.to_thread(historique.apprendre_fournisseur, d, doc["qr"])
            yield fin(fiche)
        except pdf.PdfInvalide as e:
            yield bloque("erreur", str(e), "Fichier", "Vérifier le fichier ou demander un PDF lisible à l'expéditeur.")
        except ia.ErreurIA as e:
            yield bloque("erreur", str(e), "Service IA", "Relancer le traitement. Si l'erreur revient, vérifier la clé et le crédit dans le fichier .env.")
        except Exception as e:  # une erreur inattendue ne renvoie jamais de détail interne au navigateur
            journal(f"{nom} : erreur inattendue {type(e).__name__}: {e}")
            yield bloque("erreur", "Erreur interne du serveur", "Serveur", "Relancer le traitement et consulter le journal du conteneur.")

    return StreamingResponse(etapes(), media_type="application/x-ndjson")


# ---------- Décision d'une personne : valider, corriger, rouvrir ----------

def _fiche(ident):
    liste = {d["id"]: d for d in courrier.lister()}
    if ident not in liste or not liste[ident]["fiche"]:
        raise HTTPException(404, "Document introuvable ou pas encore traité")
    return liste[ident]["fiche"]


@app.post("/api/documents/{ident}/decision")
async def decider(ident: str, donnees: dict = Body(...)):
    action, par = donnees.get("action"), normaliser.texte(donnees.get("par"), 60)
    if action not in ("valider", "corriger", "rouvrir"):
        raise HTTPException(400, "Action inconnue")
    if action != "rouvrir" and not par:
        raise HTTPException(400, "Indiquer votre nom dans les réglages")
    fiche, quand = _fiche(ident), datetime.now(HEURE).isoformat(timespec="minutes")
    if action == "corriger":
        if fiche.get("type") not in ("facture", "offre"):
            raise HTTPException(400, "Seules les factures et les offres se corrigent")
        nom, octets = courrier.lire(ident)
        doc = await asyncio.to_thread(pdf.ouvrir, octets, R.PAGES_MAX)
        champs = {**(fiche.get("d") or {}), **(donnees.get("d") or {})}
        fiche["d"] = completer(fiche["type"], normaliser.facture(champs) if fiche["type"] == "facture" else normaliser.offre(champs))
        fiche["controles"] = await asyncio.to_thread(controler, fiche["type"], fiche["d"], doc, octets, nom)
        fiche["correction"] = {"par": par, "le": quand}
    elif action == "valider":
        if fiche.get("statut") in ("erreur", "à trier à la main"):
            raise HTTPException(400, "Choisir d'abord le type du document")
        fiche["validation"] = {"par": par, "le": quand}
        if fiche.get("type") == "facture" and fiche.get("statut_calcule") != "doublon":
            # Une personne a vérifié le compte : il devient le compte habituel du fournisseur
            await asyncio.to_thread(historique.apprendre_fournisseur, fiche.get("d"), fiche.get("qr"), True)
    else:
        fiche.pop("validation", None)
    resumer(fiche)
    courrier.enregistrer_fiche(ident, fiche)
    journal(f"{fiche['nom']} : {action} par {par or '?'} → {fiche['statut']}")
    return fiche


# ---------- Fichier de paiement pour la banque ----------

@app.get("/api/paiement")
def apercu_paiement():
    factures = [d | {"montant": paiement.payable(d["fiche"])} for d in courrier.lister() if d["fiche"] and paiement.payable(d["fiche"]) is not None]
    return {"factures": [{"id": f["id"], "nom": f["nom"], "fournisseur": (f["fiche"].get("d") or {}).get("fournisseur"), "montant": f["montant"],
                          "echeance": (f["fiche"].get("d") or {}).get("echeance")} for f in factures],
            "total": round(sum(f["montant"] for f in factures), 2), "pret": controles.iban_valide(R.DEBITEUR_IBAN)}


@app.post("/api/paiement")
def creer_paiement(donnees: dict = Body(default={})):
    choisis = set(donnees.get("ids") or [])
    docs = [d for d in courrier.lister() if d["fiche"] and paiement.payable(d["fiche"]) is not None and (not choisis or d["id"] in choisis)]
    if not docs:
        raise HTTPException(400, "Aucune facture à payer : il faut des factures « ok » ou validées, avec un QR-facture, pas encore payées")
    try:
        ident, xml = paiement.creer([d["fiche"] for d in docs])
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    quand = datetime.now(HEURE).isoformat(timespec="minutes")
    for d in docs:  # une facture mise dans un fichier de paiement n'y entre plus : pas de double paiement
        courrier.enregistrer_fiche(d["id"], d["fiche"] | {"paiement": {"fichier": ident, "le": quand}})
    journal(f"Fichier de paiement {ident} : {len(docs)} factures")
    return Response(xml, media_type="application/xml", headers={"Content-Disposition": f'attachment; filename="{ident}.xml"'})


# ---------- La page ----------

app.mount("/vendor", StaticFiles(directory=STATIQUE / "vendor"), name="vendor")


@app.get("/")
def accueil():
    return FileResponse(STATIQUE / "index.html")


@app.get("/app.js")
def script():
    return FileResponse(STATIQUE / "app.js", media_type="text/javascript")


@app.get("/connexion.js")
def script_connexion():
    return FileResponse(STATIQUE / "connexion.js", media_type="text/javascript")


@app.get("/favicon.svg")
def icone():
    return FileResponse(STATIQUE / "favicon.svg", media_type="image/svg+xml")
