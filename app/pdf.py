"""Lecture du PDF et du QR-facture, sans IA : pypdfium2 et zxing-cpp."""
import threading

import pypdfium2 as pdfium
import zxingcpp

# Emplacement normé du QR-facture (fractions de page), puis le bas de page, puis toute la page
ZONES = [(.25, .66, .36, .28), (0, .6, 1, .4), (0, 0, 1, 1)]


class PdfInvalide(Exception):
    pass


# pdfium ne supporte pas deux lectures en même temps : les PDF sont ouverts un par un
_verrou = threading.Lock()


def ouvrir(octets: bytes, pages_max: int):
    with _verrou:
        return _ouvrir(octets, pages_max)


def _ouvrir(octets: bytes, pages_max: int):
    if not octets.startswith(b"%PDF-"):
        raise PdfInvalide("Ce fichier n'est pas un PDF")
    try:
        pdf = pdfium.PdfDocument(octets)
    except pdfium.PdfiumError as e:
        raise PdfInvalide("PDF illisible ou protégé par un mot de passe") from e
    try:
        if len(pdf) > pages_max:
            raise PdfInvalide(f"Plus de {pages_max} pages")
        textes, qr = [], None
        for p, page in enumerate(pdf):
            textes.append(page.get_textpage().get_text_range().replace("\r", ""))
            if qr is None:
                qr = chercher_qr(page, p)
        texte = "\n".join(textes).strip()
        return {"texte": texte, "sans_texte": len(texte) < 40, "pages": len(pdf), "qr": qr}
    finally:
        pdf.close()


PIXELS_MAX = 7000  # une page géante rendue à grande échelle saturerait la mémoire


def chercher_qr(page, p):
    cote = max(page.get_width(), page.get_height()) or 1
    for echelle in (3, 2, 4.5):
        echelle = min(echelle, PIXELS_MAX / cote)
        image = page.render(scale=echelle).to_pil().convert("L")
        L, H = image.size
        for x, y, l, h in ZONES:
            x0, y0 = int(x * L), int(y * H)
            for code in zxingcpp.read_barcodes(image.crop((x0, y0, x0 + int(l * L), y0 + int(h * H))), formats=zxingcpp.BarcodeFormat.QRCode):
                qr = lire_qr(code.text)
                if qr:
                    coins = [code.position.top_left, code.position.top_right, code.position.bottom_left, code.position.bottom_right]
                    X, Y = [c.x for c in coins], [c.y for c in coins]
                    qr["place"] = {"p": p, "x": (x0 + min(X)) / L, "y": (y0 + min(Y)) / H, "l": (max(X) - min(X)) / L, "h": (max(Y) - min(Y)) / H}
                    return qr
    return None


def lire_qr(contenu: str):
    """Structure du QR suisse (norme SIX) : une information par ligne, toujours dans le même ordre."""
    l = [s.strip() for s in contenu.replace("\r\n", "\n").split("\n")]
    if not l or l[0] != "SPC" or len(l) < 29:
        return None
    try:
        montant = float(l[18]) if l[18] else None
    except ValueError:
        montant = None
    # Adresse du bénéficiaire : S = structurée (rue, numéro, NPA, lieu), K = deux lignes libres
    adresse = {"type": l[4], "ligne1": l[6], "ligne2": l[7], "npa": l[8], "lieu": l[9], "pays": l[10]}
    return {"iban": l[3].replace(" ", ""), "creancier": l[5], "adresse": adresse, "montant": montant, "devise": l[19],
            "type_ref": l[27], "reference": l[28].replace(" ", ""), "message": l[29] if len(l) > 29 else ""}
