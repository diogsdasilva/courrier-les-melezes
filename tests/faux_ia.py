"""Faux service IA pour les tests : imite OpenAI et Infomaniak à partir du texte du PDF."""
import json, base64, re
import pypdfium2 as pdfium
from fastapi import FastAPI, Request, HTTPException
app = FastAPI()
def num(x): return float(x.replace("'",'').replace(' ',''))
def modele(t, nom):
    g=lambda r:(re.search(r,t) or [None,None])[1]
    iso=lambda d: '-'.join(reversed(d.split('.'))) if d else None
    tot=re.findall(r"(?:TOTAL(?: À PAYER| ZU BEZAHLEN)?) ([\d'.]+)",t)
    d=dict(fournisseur=t.strip().split('\n')[0].strip(), date=iso(g(r'(?:Date|Datum) (\S+)')), devise='CHF', montant_ht=num(g(r"(?:hors TVA|exkl. MWST) ([\d'.]+)")), tva=num(g(r"(?:TVA|MWST) 8.1 % ([\d'.]+)")), montant_ttc=num(tot[-1]))
    if 'OFFRE' in t:
        L=re.findall(r"^(.+?) (\d+) (-?[\d'.]+\.\d\d) (-?[\d'.]+\.\d\d)$",t,re.M)
        return dict(d, validite_date=iso(g(r'jusqu.au (\S+)')), validite_jours=None, lignes=[dict(designation=x[0],quantite=int(x[1]),prix_unitaire=num(x[2]),prix_total=num(x[3])) for x in L])
    j = g(r'(?:Échéance|Zahlbar innert) (\d+)')
    return dict(d, numero=g(r'(?:n°|Nr\.) (\S+)'), echeance_date=None,
                echeance_jours=int(j) if j else (0 if re.search('Échéance à réception', t) else None))
def typ(t): return ('offre',.97) if 'OFFRE' in t else ('facture',.99) if re.search('FACTURE|RECHNUNG',t) else ('autre',.95)
def texte_pdf(b):
    from app.pdf import _verrou  # pdfium ne supporte pas deux lectures en même temps, même dans les tests
    with _verrou:
        p = pdfium.PdfDocument(b); return '\n'.join(x.get_textpage().get_text_range() for x in p).replace('\r','')


@app.post("/v1/decisions")
async def decisions(r: Request):
    if r.headers.get("authorization") != "Bearer CLE-TEST": raise HTTPException(401)
    b = await r.json(); t, c = typ(b["input"])
    return {"answers":[{"type":"choice","name":"type","choice":t,"confidence":c,"probabilities":[]}]}
@app.post("/v1/responses")
async def responses(r: Request):
    b = await r.json(); f = b["input"][0]["content"][0]
    t = texte_pdf(base64.b64decode(f["file_data"].split(",")[1]))
    return {"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(modele(t, f["filename"]))}]}]}
@app.post("/2/ai/{p}/openai/v1/chat/completions")
async def chat(p: str, r: Request):
    if r.headers.get("authorization") != "Bearer JETON-TEST": raise HTTPException(401)
    b = await r.json(); assert b["stream"] is False
    t = b["messages"][1]["content"]; tri = "confiance" in b["messages"][0]["content"]
    o = dict(zip(("type","confiance"), typ(t))) if tri else modele(t, "")
    return {"choices":[{"message":{"content":"```json\n"+json.dumps(o)+"\n```"}}]}
