"""Les appels aux modèles. Le serveur appelle OpenAI et Infomaniak de la même manière : une adresse, une clé, du JSON."""
import asyncio
import base64
import json

import httpx

from . import reglages as R
from .demandes import DEMANDE_TRI, SCHEMA_TRI, TYPES


class ErreurIA(Exception):
    pass


_client = httpx.AsyncClient(timeout=httpx.Timeout(120, connect=15))
_places = asyncio.Semaphore(R.APPELS_MAX)


async def _appeler(service, url, corps=None):
    async with _places:
        return await _appeler_sans_file(service, url, corps)


async def _appeler_sans_file(service, url, corps=None):
    cle = R.OPENAI_CLE if service == "openai" else R.INFOMANIAK_JETON
    for essai in range(4):
        try:
            r = await (_client.post(url, json=corps, headers={"Authorization": f"Bearer {cle}"}) if corps is not None
                       else _client.get(url, headers={"Authorization": f"Bearer {cle}"}))
        except httpx.TimeoutException as e:
            if essai < 2:
                continue
            raise ErreurIA(f"{service} met trop de temps à répondre") from e
        except httpx.HTTPError as e:
            if essai < 2:
                await asyncio.sleep(2)
                continue
            raise ErreurIA(f"{service} ne répond pas ({type(e).__name__})") from e
        if (r.status_code == 429 or r.status_code >= 500) and essai < 3:
            await asyncio.sleep(min(float(r.headers.get("Retry-After") or 2 ** (essai + 1)), 30))
            continue
        try:
            donnees = r.json()
        except ValueError:
            donnees = {}
        if r.status_code == 401:
            raise ErreurIA(f"Clé {service} refusée : vérifiez le fichier .env du serveur")
        if r.status_code == 429:
            raise ErreurIA(f"{service} refuse la demande : crédit épuisé ou limite atteinte")
        if not r.is_success:
            err = donnees.get("error") or {}
            raise ErreurIA(f"{service}, erreur {r.status_code} : {err.get('message') or err.get('description') or 'sans détail'}")
        return donnees
    raise ErreurIA(f"{service} reste indisponible")


# OpenAI : API Decisions pour trier, API Responses pour extraire (le PDF part tel quel)
async def _openai_trier(texte):
    r = await _appeler("openai", f"{R.OPENAI_URL}/decisions", {
        "model": R.OPENAI_MODELE, "input": texte,
        "questions": [{"type": "choice", "name": "type", "instructions": DEMANDE_TRI, "choices": TYPES}]})
    a = r["answers"][0]
    if a.get("type") != "choice":
        return {"type": None, "confiance": 0, "probabilites": []}
    return {"type": a["choice"], "confiance": a["confidence"], "probabilites": a.get("probabilities", [])}


async def _openai_responses(nom, pdf, demande, schema=None):
    corps = {"model": R.OPENAI_MODELE, "store": False, "instructions": demande,
             "input": [{"role": "user", "content": [
                 {"type": "input_file", "filename": nom, "file_data": "data:application/pdf;base64," + base64.b64encode(pdf).decode()},
                 {"type": "input_text", "text": "Voici le document."}]}]}
    if schema:
        corps["text"] = {"format": {"type": "json_schema", "name": "document", "strict": True, "schema": schema}}
    r = await _appeler("openai", f"{R.OPENAI_URL}/responses", corps)
    if r.get("status") != "completed":
        raise ErreurIA("Réponse incomplète du modèle")
    contenu = [c for o in r["output"] if o.get("type") == "message" for c in o["content"]]
    if any(c.get("type") == "refusal" for c in contenu):
        raise ErreurIA("Le modèle a refusé de répondre")
    sortie = "".join(c["text"] for c in contenu if c.get("type") == "output_text")
    return json.loads(sortie) if schema else sortie


# Infomaniak : format « chat completions », on envoie le texte du document
async def _infomaniak_chat(texte, demande, schema):
    r = await _appeler("infomaniak", f"{R.INFOMANIAK_URL}/2/ai/{R.INFOMANIAK_PRODUIT}/openai/v1/chat/completions", {
        "model": R.INFOMANIAK_MODELE, "stream": False, "temperature": 0,
        "messages": [{"role": "system", "content": f"{demande}\nRéponds uniquement avec un objet JSON conforme à ce schéma :\n{json.dumps(schema, ensure_ascii=False)}"},
                     {"role": "user", "content": texte}],
        "response_format": {"type": "json_schema", "json_schema": {"name": "document", "strict": True, "schema": schema}}})
    sortie = (r.get("choices") or [{}])[0].get("message", {}).get("content") or ""
    try:
        return json.loads(sortie[sortie.index("{"): sortie.rindex("}") + 1])
    except ValueError as e:
        raise ErreurIA("Le modèle n'a pas répondu en JSON") from e


async def trier(service, texte):
    if service == "openai":
        return await _openai_trier(texte)
    consigne = DEMANDE_TRI + "\n" + "\n".join(f"- {t['value']} : {t['description']}" for t in TYPES) + "\nconfiance : entre 0 et 1."
    r = await _infomaniak_chat(texte, consigne, SCHEMA_TRI)
    return {"type": r.get("type"), "confiance": r.get("confiance") or 0, "probabilites": []}


async def extraire(service, nom, pdf, texte, demande, schema):
    if service == "openai":
        return await _openai_responses(nom, pdf, demande, schema)
    return await _infomaniak_chat(texte, demande, schema)


async def transcrire(nom, pdf):
    from .demandes import DEMANDE_TRANSCRIPTION
    return await _openai_responses(nom, pdf, DEMANDE_TRANSCRIPTION)
