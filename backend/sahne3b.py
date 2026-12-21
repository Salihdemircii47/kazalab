"""
Adli kaza animasyonu tarzında 3D video.

Kuşbakışı simülasyonla (sahne.py) aynı yörüngeleri, hızları ve temas anını kullanır; görüntüyü
perspektif kamerayla çizer. Kamera geniş bir kuşbakışından çarpışma noktasına doğru yaklaşır.
Üzerine üst başlık, yola yazılı sokak adları, yön okları, "A Aracı / B Aracı" etiketleri, araçların
geçtiği yolu gösteren kesikli çizgi ve çarpışma işareti çizilir.

Bütün yazı ve işaretler hesaplanan sahneden gelir. Trafik ışığı gibi tutanakta olmayan ve kusur izlenimi verebilecek ögeler bilerek çizilmez.
"""
from __future__ import annotations

import math
import os
import random
import re
import subprocess

from PIL import Image, ImageChops, ImageDraw, ImageFont

from sahne import (_FONT_ADAYLARI, CAR_L, CAR_W, CX, CY, H, LW, W, YON_VEK, Sahne, SahneHatasi, _ffmpeg_yolu,
                   _renk, _serit_noktasi, seritler, yari_genislik, yorunge_olustur, zamanlama_bul)

S = 2                       # süper örnekleme
DOKU = 2                    # zemin dokusu: dünya pikseli başına doku pikseli
KALDIRIM = 34               # kaldırım genişliği (≈1,7 m)
FPS = 24                    # video kare hızı
GUNES = (-0.42, -0.55, 0.72)  # kuzeybatıdan, yukarıdan gelen ışık

BLOK = (44, 48, 54)
KALDIRIM_RENK = (150, 151, 148)
ASFALT = (68, 70, 74)
BEYAZ = (230, 230, 226)
SARI = (214, 170, 52)
KIRMIZI = (226, 34, 40)
KONTUR = (16, 18, 22)


# ----------------------------------------------------------------------------
# Küçük vektör yardımcıları
# ----------------------------------------------------------------------------
def _fark(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _nokta(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _capraz(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _birim(a):
    n = math.sqrt(_nokta(a, a)) or 1e-9
    return (a[0] / n, a[1] / n, a[2] / n)


GUNES = _birim(GUNES)


def _ters3(m):
    (a, b, c), (d, e, f), (g, h, i) = m
    A, B, C = e * i - f * h, -(d * i - f * g), d * h - e * g
    det = a * A + b * B + c * C
    return [[A / det, -(b * i - c * h) / det, (b * f - c * e) / det],
            [B / det, (a * i - c * g) / det, -(a * f - c * d) / det],
            [C / det, -(a * h - b * g) / det, (a * e - b * d) / det]]


def _carp3(m, n):
    return [[sum(m[r][k] * n[k][c] for k in range(3)) for c in range(3)] for r in range(3)]


def _ease(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def _parlat(renk, oran):
    return tuple(int(c + (255 - c) * oran) for c in renk)


# ----------------------------------------------------------------------------
# Kamera (dünya: x sağ, y aşağı = kağıdın altı, z yukarı; birim = sahne pikseli ≈ 5 cm)
# ----------------------------------------------------------------------------
class Kamera:
    def __init__(self, hedef=(CX, CY - 10, 0.0), mesafe=560.0, egim_derece=52.0, dikey_fov=44.0,
                 genislik=W * S, yukseklik=H * S, yaw_derece=0.0):
        e, a = math.radians(egim_derece), math.radians(yaw_derece)
        yatay = mesafe * math.cos(e)
        # yaw = 0: kamera güneyde (kağıdın altında) durup kuzeye bakar
        self.C = (hedef[0] + yatay * math.sin(a), hedef[1] + yatay * math.cos(a), mesafe * math.sin(e))
        self.f = _birim(_fark((hedef[0], hedef[1], 0.0), self.C))
        self.r = _birim(_capraz((0.0, 0.0, 1.0), self.f))
        self.u = _capraz(self.f, self.r)
        self.w, self.h = genislik, yukseklik
        self.odak = (yukseklik / 2) / math.tan(math.radians(dikey_fov) / 2)

    def izdusum(self, p):
        d = _fark(p, self.C)
        zc = max(_nokta(d, self.f), 1.0)
        return (self.w / 2 + self.odak * _nokta(d, self.r) / zc, self.h / 2 - self.odak * _nokta(d, self.u) / zc)

    def derinlik(self, p):
        return _nokta(_fark(p, self.C), self.f)

    def zemin_matrisi(self):
        """Zemin düzlemi (x, y, 1) -> ekran (homojen) 3x3 matris."""
        satirlar = []
        for v in (tuple(self.odak * a + self.w / 2 * b for a, b in zip(self.r, self.f)),
                  tuple(-self.odak * a + self.h / 2 * b for a, b in zip(self.u, self.f)),
                  self.f):
            satirlar.append([v[0], v[1], -_nokta(v, self.C)])
        return satirlar

    def ekrandan_zemine(self, sx, sy):
        m = _ters3(self.zemin_matrisi())
        x, y, w = (m[i][0] * sx + m[i][1] * sy + m[i][2] for i in range(3))
        return x / w, y / w


# ----------------------------------------------------------------------------
# Yazı tipleri ve sokak adları
# ----------------------------------------------------------------------------
_fontlar = {}


def _font(px, kalin=False):
    anahtar = (int(px), kalin)
    if anahtar not in _fontlar:
        for aday in _FONT_ADAYLARI[kalin]:
            try:
                _fontlar[anahtar] = ImageFont.truetype(aday, int(px))
                break
            except OSError:
                continue
        else:
            _fontlar[anahtar] = ImageFont.load_default(int(px))
    return _fontlar[anahtar]


_KISALTMALAR = ((r"\b(?:Cad|Cd)\.?$", "Caddesi"), (r"\b(?:Sok|Sk)\.?$", "Sokak"),
                (r"\b(?:Bulv|Blv|Bul)\.?$", "Bulvarı"))


def _guvenli_ad(ad):
    ad = " ".join((ad or "").split())
    return "" if not ad or any(c in ad for c in "[]*#") else ad


def yol_yazisi(ad):
    """Yola boyanacak ad: 'Ergenekon Cd.' -> 'Ergenekon Caddesi'."""
    ad = _guvenli_ad(ad)
    for desen, uzun in _KISALTMALAR:
        ad = re.sub(desen, uzun, ad, flags=re.IGNORECASE)
    return ad


def baslik_metni(sahne: Sahne):
    adlar = [a for a in (_guvenli_ad(y.ad) for y in sahne.yollar) if a]
    return ("Kaza Krokisi:", " & ".join(adlar)) if adlar else ("Kaza Krokisi", "")


# ----------------------------------------------------------------------------
# Zemin dokusu
# ----------------------------------------------------------------------------
def _gurultulu(boyut, renk, siddet=10):
    taban = Image.new("RGB", boyut, renk)
    gurultu = Image.effect_noise(boyut, siddet).convert("RGB")
    return ImageChops.add(taban, gurultu, scale=1.0, offset=-128)


def _yol_bilgisi(sahne: Sahne):
    yatay = next((y for y in sahne.yollar if y.eksen == "yatay"), None)
    dikey = next((y for y in sahne.yollar if y.eksen == "dikey"), None)
    return yatay, dikey, yari_genislik(yatay), yari_genislik(dikey), set(sahne.kavsak_kollari)


def _yol_parcalari(sahne: Sahne, sinir):
    """Asfalt dikdörtgenleri: [(kol, (x1, y1, x2, y2))] ve kavşak kutusu."""
    yatay, dikey, hy, hd, kollar = _yol_bilgisi(sahne)
    X0, Y0, X1, Y1 = sinir
    parcalar = []
    if yatay:
        if "sol" in kollar:
            parcalar.append(("sol", (X0, CY - hy, CX - hd, CY + hy)))
        if "sag" in kollar:
            parcalar.append(("sag", (CX + hd, CY - hy, X1, CY + hy)))
    if dikey:
        if "ust" in kollar:
            parcalar.append(("ust", (CX - hd, Y0, CX + hd, CY - hy)))
        if "alt" in kollar:
            parcalar.append(("alt", (CX - hd, CY + hy, CX + hd, Y1)))
    kutu = (CX - hd, CY - hy, CX + hd, CY + hy) if (yatay and dikey) else None
    return parcalar, kutu


GIREN_YON = {"sol": "saga", "sag": "sola", "ust": "asagi", "alt": "yukari"}   # kavşağa doğru akış
KOL_ISARET = {"sol": -1, "sag": 1, "ust": -1, "alt": 1}                       # kavşaktan uzaklaşma yönü


def _kol_noktasi(kol, kenar, uzaklik, ofset):
    """Kolun kavşak kenarından `uzaklik` kadar dışarıdaki, eksenden `ofset` kaymış nokta."""
    if kol in ("sol", "sag"):
        return (kenar + KOL_ISARET[kol] * uzaklik, CY + ofset)
    return (CX + ofset, kenar + KOL_ISARET[kol] * uzaklik)


def _zemin_oku(d, t, merkez, yon, boy=58):
    fx, fy = YON_VEK[yon]
    rx, ry = -fy, fx
    x, y = merkez
    L = boy / 2
    govde = [(x - fx * L - rx * 4, y - fy * L - ry * 4), (x + fx * L * 0.15 - rx * 4, y + fy * L * 0.15 - ry * 4),
             (x + fx * L * 0.15 + rx * 4, y + fy * L * 0.15 + ry * 4), (x - fx * L + rx * 4, y - fy * L + ry * 4)]
    uc = [(x + fx * L, y + fy * L), (x + fx * L * 0.1 - rx * 13, y + fy * L * 0.1 - ry * 13),
          (x + fx * L * 0.1 + rx * 13, y + fy * L * 0.1 + ry * 13)]
    d.polygon([t(p) for p in govde], fill=BEYAZ)
    d.polygon([t(p) for p in uc], fill=BEYAZ)


def _zemine_yazi(img, metin, merkez, yukseklik, dikey, azami_uzunluk):
    """Asfalta boyanmış (hafif aşınmış) yazı; merkez ve ölçüler doku pikselidir."""
    font = _font(yukseklik, True)
    sol, ust, sag, alt = font.getbbox(metin)
    if sag - sol > azami_uzunluk:
        font = _font(max(12, yukseklik * azami_uzunluk / (sag - sol)), True)
        sol, ust, sag, alt = font.getbbox(metin)
    katman = Image.new("L", (sag - sol + 8, alt - ust + 8), 0)
    ImageDraw.Draw(katman).text((4 - sol, 4 - ust), metin, font=font, fill=205)
    if dikey:
        katman = katman.rotate(90, expand=True)   # aşağıdan yukarı okunur
    x, y = int(merkez[0] - katman.width / 2), int(merkez[1] - katman.height / 2)
    img.paste((236, 236, 232), (x, y, x + katman.width, y + katman.height), katman)


def zemin_dokusu(sahne: Sahne, sinir, odak=None):
    """Dünya sınırları (X0, Y0, X1, Y1) için yukarıdan bakan zemin: koyu adalar, kaldırım, asfalt, işaretler.
    odak: tek yollu sahnede sokak adının yazılacağı çarpışma noktası."""
    X0, Y0, X1, Y1 = sinir
    boyut = (int((X1 - X0) * DOKU), int((Y1 - Y0) * DOKU))

    def t(p):
        return ((p[0] - X0) * DOKU, (p[1] - Y0) * DOKU)

    def dikdortgen(d, x1, y1, x2, y2, **kw):
        d.rectangle([t((x1, y1)), t((x2, y2))], **kw)

    img = _gurultulu(boyut, BLOK, 8)
    d = ImageDraw.Draw(img)
    for x in range(int(X0) // 80 * 80, int(X1), 80):                # adalarda hafif ızgara
        d.line([t((x, Y0)), t((x, Y1))], fill=(54, 58, 65), width=DOKU)
    for y in range(int(Y0) // 80 * 80, int(Y1), 80):
        d.line([t((X0, y)), t((X1, y))], fill=(54, 58, 65), width=DOKU)

    yatay, dikey, hy, hd, kollar = _yol_bilgisi(sahne)
    parcalar, kutu = _yol_parcalari(sahne, sinir)
    k = KALDIRIM

    # Kaldırımlar
    kaldirim = _gurultulu(boyut, KALDIRIM_RENK, 8)
    maske = Image.new("L", boyut, 0)
    md = ImageDraw.Draw(maske)
    for kol, (x1, y1, x2, y2) in parcalar:
        if kol in ("sol", "sag"):
            dikdortgen(md, x1, y1 - k, x2, y2 + k, fill=255)
        else:
            dikdortgen(md, x1 - k, y1, x2 + k, y2, fill=255)
    if kutu:
        dikdortgen(md, kutu[0] - k, kutu[1] - k, kutu[2] + k, kutu[3] + k, fill=255)
    img.paste(kaldirim, (0, 0), maske)
    for kol, (x1, y1, x2, y2) in parcalar:                            # plak derzleri
        if kol in ("sol", "sag"):
            for x in range(int(x1), int(x2), 40):
                for ya, yb in ((y1 - k, y1), (y2, y2 + k)):
                    d.line([t((x, ya)), t((x, yb))], fill=(132, 133, 130), width=2)
        else:
            for y in range(int(y1), int(y2), 40):
                for xa, xb in ((x1 - k, x1), (x2, x2 + k)):
                    d.line([t((xa, y)), t((xb, y))], fill=(132, 133, 130), width=2)

    # Asfalt
    asfalt = _gurultulu(boyut, ASFALT, 11)
    maske = Image.new("L", boyut, 0)
    md = ImageDraw.Draw(maske)
    for _, (x1, y1, x2, y2) in parcalar:
        dikdortgen(md, x1, y1, x2, y2, fill=255)
    if kutu:
        dikdortgen(md, *kutu, fill=255)
    img.paste(asfalt, (0, 0), maske)

    def kesik(a, b, uzun=30, bosluk=24, kalinlik=3):
        L = math.dist(a, b)
        if L <= 0:
            return
        ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        s = 0.0
        while s < L:
            e = min(s + uzun, L)
            d.line([t((a[0] + ux * s, a[1] + uy * s)), t((a[0] + ux * e, a[1] + uy * e))], fill=BEYAZ,
                   width=kalinlik * DOKU)
            s += uzun + bosluk

    gecit = 70 if kutu else 0          # yaya geçidi için kavşak önünde bırakılan bölüm
    for kol, (x1, y1, x2, y2) in parcalar:
        yol = yatay if kol in ("sol", "sag") else dikey
        yari = hy if yol is yatay else hd
        # Kavşağa bakan kenar ve işaretlerin bittiği nokta
        if kol == "sol":
            kenar, x2 = x2, x2 - gecit
        elif kol == "sag":
            kenar, x1 = x1, x1 + gecit
        elif kol == "ust":
            kenar, y2 = y2, y2 - gecit
        else:
            kenar, y1 = y1, y1 + gecit
        # Bordür ve sarı kenar çizgileri
        for o, renk, kal, pay in ((-yari, (196, 196, 190), 3, 0), (yari, (196, 196, 190), 3, 0),
                                  (-yari + 7, SARI, 3, 0), (yari - 7, SARI, 3, 0)):
            if yol is yatay:
                d.line([t((x1, CY + o)), t((x2, CY + o))], fill=renk, width=kal * DOKU)
            else:
                d.line([t((CX + o, y1)), t((CX + o, y2))], fill=renk, width=kal * DOKU)
        # Şerit ve orta çizgiler
        for i in range(1, yol.serit_sayisi):
            o = -yari + i * LW
            orta = (not yol.tek_yon) and i == yol.serit_sayisi // 2
            for dd in ((-3, 3) if orta else (0,)):
                a = (x1, CY + o + dd) if yol is yatay else (CX + o + dd, y1)
                b = (x2, CY + o + dd) if yol is yatay else (CX + o + dd, y2)
                if orta:
                    d.line([t(a), t(b)], fill=BEYAZ, width=2 * DOKU)
                else:
                    kesik(a, b)
        # Kavşak kolunda: yön okları (her şeritte), dur çizgisi, yaya geçidi
        for ofset, yon in seritler(yol):
            if kutu:
                for uzaklik in (gecit + 300, gecit + 640):
                    _zemin_oku(d, t, _kol_noktasi(kol, kenar, uzaklik, ofset), yon)
            if kutu and yon == GIREN_YON[kol]:
                a = _kol_noktasi(kol, kenar, gecit + 6, ofset - LW / 2 + 5)
                b = _kol_noktasi(kol, kenar, gecit + 12, ofset + LW / 2 - 5)
                dikdortgen(d, min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]), fill=BEYAZ)
        if kutu:
            if kol in ("sol", "sag"):
                xb = kutu[0] - 62 if kol == "sol" else kutu[2] + 8
                for y in range(int(CY - hy + 6), int(CY + hy - 6), 16):
                    dikdortgen(d, xb, y, xb + 54, y + 8, fill=BEYAZ)
            else:
                yb = kutu[1] - 62 if kol == "ust" else kutu[3] + 8
                for x in range(int(CX - hd + 6), int(CX + hd - 6), 16):
                    dikdortgen(d, x, yb, x + 8, yb + 54, fill=BEYAZ)

    # Sokak adları yakın planda da görünsün diye kavşağa (tek yolda çarpışma noktasına) yakın yazılır;
    # yatay yolda kameraya yakın şeride, dikey yolda uzak kola.
    if kutu:
        for yol in (yatay, dikey):
            metin = yol_yazisi(yol.ad)
            if not metin:
                continue
            if yol is yatay:
                kol = "sag" if "sag" in kollar else "sol"
                merkez = _kol_noktasi(kol, (CX + hd) if kol == "sag" else (CX - hd), gecit + 150, hy - LW / 2)
            else:
                kol = "ust" if "ust" in kollar else "alt"
                merkez = _kol_noktasi(kol, (CY - hy) if kol == "ust" else (CY + hy), gecit + 150, hd - LW / 2)
            _zemine_yazi(img, metin, t(merkez), 30 * DOKU, dikey=yol is dikey, azami_uzunluk=220 * DOKU)
    else:
        yol = yatay or dikey
        yazi_ekseni = ((odak[0] if yol is yatay else odak[1]) if odak else (CX if yol is yatay else CY)) + 230
        for ofset, yon in seritler(yol):
            for ek in (-1330, -810, -290, 290, 810, 1330):
                _zemin_oku(d, t, _serit_noktasi(yol, ofset, yazi_ekseni + ek), yon)
        metin = yol_yazisi(yol.ad)
        if metin:
            merkez = _serit_noktasi(yol, (hy if yol is yatay else hd) - LW / 2, yazi_ekseni)
            _zemine_yazi(img, metin, t(merkez), 30 * DOKU, dikey=yol is dikey, azami_uzunluk=220 * DOKU)

    return img


# ----------------------------------------------------------------------------
# 3D katılar (yüz listeleri)
# ----------------------------------------------------------------------------
def _golgele(renk, normal, isik=0.5):
    k = 0.52 + isik * max(0.0, _nokta(normal, GUNES)) + 0.12 * max(0.0, normal[2])
    return tuple(min(255, int(c * k)) for c in renk)


def _gorunur_yuzler(kamera, yuzler, merkez):
    """Dışbükey bir katının kameraya bakan yüzleri (birbirini örtmezler)."""
    sonuc = []
    for noktalar, renk, *ek in yuzler:
        n = _birim(_capraz(_fark(noktalar[1], noktalar[0]), _fark(noktalar[2], noktalar[0])))
        orta = tuple(sum(p[i] for p in noktalar) / len(noktalar) for i in range(3))
        if _nokta(n, _fark(orta, merkez)) < 0:
            n = (-n[0], -n[1], -n[2])
        if _nokta(n, _fark(kamera.C, orta)) > 0:
            sonuc.append((noktalar, renk, n, ek[0] if ek else None))
    return sonuc


def _ciz_yuzler(d, kamera, yuzler, isik=0.5):
    for noktalar, renk, n, ekler in yuzler:
        d.polygon([kamera.izdusum(p) for p in noktalar], fill=_golgele(renk, n, isik))
        for ek_nokta, ek_renk in (ekler or ()):
            d.polygon([kamera.izdusum(p) for p in ek_nokta], fill=ek_renk)


# ----------------------------------------------------------------------------
# Araç modeli
# ----------------------------------------------------------------------------
def _yerel(merkez, aci):
    fx, fy = math.cos(aci), math.sin(aci)
    rx, ry = -fy, fx

    def donustur(u, v, z):
        return (merkez[0] + fx * u + rx * v, merkez[1] + fy * u + ry * v, z)
    return donustur


def arac_katilari(merkez, aci, renk_hex):
    """[(yüzler, merkez)] — gövde ve kabin ayrı dışbükey katılar."""
    P = _yerel(merkez, aci)
    renk = _renk(renk_hex)
    L, Wd = CAR_L / 2, CAR_W / 2
    z0, z1, z2 = 6.0, 19.0, 31.0

    alt = [P(L, -Wd, z0), P(L, Wd, z0), P(-L, Wd, z0), P(-L, -Wd, z0)]
    ust = [P(L - 3, -Wd + 1, z1), P(L - 3, Wd - 1, z1), P(-L + 2, Wd - 1, z1), P(-L + 2, -Wd + 1, z1)]
    on, sag, arka, sol = ([alt[0], alt[1], ust[1], ust[0]], [alt[1], alt[2], ust[2], ust[1]],
                          [alt[2], alt[3], ust[3], ust[2]], [alt[3], alt[0], ust[0], ust[3]])
    far = (246, 244, 226)
    stop = (176, 22, 26)
    on_ekler = [([P(L + 0.3, v - 5, 12), P(L + 0.3, v + 5, 12), P(L - 1, v + 5, 16), P(L - 1, v - 5, 16)], far)
                for v in (-Wd + 7, Wd - 7)]
    arka_ekler = [([P(-L - 0.3, v - 5, 12), P(-L - 0.3, v + 5, 12), P(-L + 1, v + 5, 16), P(-L + 1, v - 5, 16)], stop)
                  for v in (-Wd + 6, Wd - 6)]

    def tekerler(v):
        isaret = 1 if v > 0 else -1
        return [([P(u - 7, v + isaret * 0.6, 0.5), P(u + 7, v + isaret * 0.6, 0.5),
                  P(u + 7, v + isaret * 0.6, 13), P(u - 7, v + isaret * 0.6, 13)], (24, 24, 26))
                for u in (L * 0.62, -L * 0.6)]

    govde = [(on, renk, on_ekler), (sag, renk, tekerler(Wd)), (arka, renk, arka_ekler), (sol, renk, tekerler(-Wd)),
             (ust, renk)]
    govde_merkez = P(0, 0, (z0 + z1) / 2)

    cam = (34, 44, 56)
    ka = [P(L * 0.22, -Wd + 2, z1), P(L * 0.22, Wd - 2, z1), P(-L * 0.62, Wd - 2, z1), P(-L * 0.62, -Wd + 2, z1)]
    ku = [P(-L * 0.08, -Wd + 5, z2), P(-L * 0.08, Wd - 5, z2), P(-L * 0.48, Wd - 5, z2), P(-L * 0.48, -Wd + 5, z2)]
    kabin = [([ka[0], ka[1], ku[1], ku[0]], cam), ([ka[1], ka[2], ku[2], ku[1]], cam),
             ([ka[2], ka[3], ku[3], ku[2]], cam), ([ka[3], ka[0], ku[0], ku[3]], cam), (ku, renk)]
    kabin_merkez = P(-L * 0.25, 0, (z1 + z2) / 2)
    return [(govde, govde_merkez), (kabin, kabin_merkez)]


def arac_golgesi(merkez, aci):
    P = _yerel(merkez, aci)
    L, Wd = CAR_L / 2 + 2, CAR_W / 2 + 2
    kx, ky = 9.0, 11.0  # güneydoğuya düşen gölge
    return [(x + kx, y + ky) for x, y, _ in (P(L, -Wd, 0), P(L, Wd, 0), P(-L, Wd, 0), P(-L, -Wd, 0))]


# ----------------------------------------------------------------------------
# Zaman ve kamera planı
# ----------------------------------------------------------------------------
def zaman_plani(t_temas, azami=10):
    """(giriş, toplam süre). Toplam tam saniyedir ve 10 sn'yi aşmaz.
    Giriş, araçların temas öncesi görünen süresidir; uzun yaklaşmalarda negatif olabilir
    (video, araçlar yolun ortasındayken başlar)."""
    giris, bekle = 1.0, 3.0
    ham = giris + t_temas + bekle
    if ham > azami:
        return azami - bekle - t_temas, float(azami)
    return giris, float(min(azami, max(5, math.ceil(ham - 1e-6))))


def _yol_al(v, ts, t_temas, tau=0.07):
    """Sabit hızla gelir; temas sonrası kısa, sönümlü ilerleme (ezilme hissi)."""
    if ts <= t_temas:
        return v * ts
    return v * t_temas + v * tau * (1 - math.exp(-(ts - t_temas) / tau))


def _poz(yor, s):
    """Yörüngede konum; s < 0 ise başlangıçtan geriye doğru uzatılır (araç kadraja girerken)."""
    if s >= 0:
        return yor.poz(s)
    (x, y), a = yor.poz(0.0)
    return (x + math.cos(a) * s, y + math.sin(a) * s), a


def _kadraja_sigar(kamera, noktalar):
    for p in noktalar:
        if kamera.derinlik(p) <= 1:
            return False
        sx, sy = kamera.izdusum(p)
        if not (0.07 * kamera.w <= sx <= 0.93 * kamera.w and 0.15 * kamera.h <= sy <= 0.93 * kamera.h):
            return False
    return True


class _Ayar:
    def __init__(self, hedef, mesafe, egim, yaw):
        self.hedef, self.mesafe, self.egim, self.yaw = hedef, mesafe, egim, yaw

    def kamera(self):
        return Kamera(hedef=(self.hedef[0], self.hedef[1], 0.0), mesafe=self.mesafe, egim_derece=self.egim,
                      yaw_derece=self.yaw)


def kamera_plani(sahne: Sahne, temas_noktasi, baslangiclar):
    """(başlangıç, bitiş) kamera ayarları: geniş kuşbakışından temas noktasına yaklaşma."""
    noktalar = [(temas_noktasi[0], temas_noktasi[1], 0.0)]
    for x, y in baslangiclar:
        noktalar += [(x + dx, y + dy, 0.0) for dx in (-40, 40) for dy in (-40, 40)]
    if len(sahne.yollar) == 2:
        yatay, dikey, hy, hd, _ = _yol_bilgisi(sahne)
        noktalar += [(CX + sx * (hd + KALDIRIM), CY + sy * (hy + KALDIRIM), 0.0) for sx in (-1, 1) for sy in (-1, 1)]
    xs, ys = [p[0] for p in noktalar], [p[1] for p in noktalar]
    hedef = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    bas = _Ayar(hedef, 1500.0, 62.0, 0.0)
    for mesafe in range(640, 1501, 40):
        aday = _Ayar(hedef, float(mesafe), 62.0, 0.0)
        if _kadraja_sigar(aday.kamera(), noktalar):
            bas = aday
            break
    yaw = 14.0 if temas_noktasi[0] >= CX else -14.0
    son = _Ayar(temas_noktasi, 440.0, 44.0, yaw)
    return bas, son


def _ara_ayar(bas: _Ayar, son: _Ayar, u, ek_yaklasma=0.0):
    k = _ease(u)
    hedef = (bas.hedef[0] + (son.hedef[0] - bas.hedef[0]) * k, bas.hedef[1] + (son.hedef[1] - bas.hedef[1]) * k)
    mesafe = bas.mesafe * (son.mesafe / bas.mesafe) ** k * (1 - ek_yaklasma)
    return _Ayar(hedef, mesafe, bas.egim + (son.egim - bas.egim) * k, bas.yaw + (son.yaw - bas.yaw) * k)


def _zemin_sinirlari(kamera):
    koseler = [kamera.ekrandan_zemine(x, y) for x, y in ((0, 0), (kamera.w, 0), (0, kamera.h), (kamera.w, kamera.h))]
    xs, ys = [p[0] for p in koseler], [p[1] for p in koseler]
    return (min(xs) - 60, min(ys) - 60, max(xs) + 60, max(ys) + 60)


# ----------------------------------------------------------------------------
# Ekran katmanları: iz, etiket, çarpışma, başlık
# ----------------------------------------------------------------------------
def _iz_ciz(d, kamera, yor, s0, s1, renk):
    """Aracın geçtiği yol: zemine yatık kesikli çizgi."""
    cizgi, bosluk, adim = 16.0, 11.0, 4.0
    s = s0
    while s < s1 - 1:
        e = min(s + cizgi, s1)
        noktalar = []
        q = s
        while True:
            (x, y), _ = _poz(yor, q)
            noktalar.append(kamera.izdusum((x, y, 0.6)))
            if q >= e:
                break
            q = min(q + adim, e)
        if len(noktalar) > 1:
            d.line(noktalar, fill=renk, width=int(3.2 * S))
        s += cizgi + bosluk


def _etiket_konumlari(kamera, araclar):
    """Araç etiketlerinin ekran konumu; çarpışmada üst üste binmesinler diye yana açılır."""
    konum = {e: list(kamera.izdusum((m[0], m[1], 48.0))) for e, m, _ in araclar}
    if len(konum) == 2:
        (e1, p1), (e2, p2) = sorted(konum.items(), key=lambda kv: kv[1][0])
        gerek = 118 * S
        if p2[0] - p1[0] < gerek and abs(p2[1] - p1[1]) < 26 * S:
            orta = (p1[0] + p2[0]) / 2
            p1[0], p2[0] = orta - gerek / 2, orta + gerek / 2
    return konum


def _etiket_ciz(d, konum, harf, renk):
    f = _font(19 * S, True)
    w1, w2 = d.textlength(harf, font=f), d.textlength(" Aracı", font=f)
    x, y = konum[0] - (w1 + w2) / 2, konum[1]
    kalinlik = S + 1
    d.text((x, y), harf, font=f, fill=_parlat(renk, 0.3), anchor="ls", stroke_width=kalinlik, stroke_fill=KONTUR)
    d.text((x + w1, y), " Aracı", font=f, fill=(255, 255, 255), anchor="ls", stroke_width=kalinlik,
           stroke_fill=KONTUR)


def _kivilcim_listesi():
    rnd = random.Random(5)
    renkler = [(255, 246, 206), (255, 216, 112), (255, 172, 62), (255, 130, 42)]
    sonuc = []
    for _ in range(90):
        aci = rnd.uniform(0, 2 * math.pi)
        hiz = rnd.uniform(140, 640) * S
        sonuc.append((math.cos(aci) * hiz, math.sin(aci) * hiz * 0.7 - rnd.uniform(80, 280) * S,
                      rnd.uniform(0.25, 0.9), rnd.choice(renkler), rnd.uniform(0.0, 0.14)))
    return sonuc


KIVILCIMLAR = _kivilcim_listesi()


def _parlama(img, x, y, r, alfa):
    r = max(2, int(r))
    katman = Image.new("RGBA", (2 * r + 1, 2 * r + 1), (0, 0, 0, 0))
    kd = ImageDraw.Draw(katman)
    for i in range(7):
        rr = r * (1 - i / 7)
        kd.ellipse([r - rr, r - rr, r + rr, r + rr], fill=(255, 236, 188, int(alfa * (i + 1) / 7)))
    img.paste(katman, (int(x) - r, int(y) - r), katman)


def _carpisma_ciz(img, d, kamera, nokta, dt):
    """Temas anından dt saniye sonra: parlama, kıvılcım, kırmızı halka ve 'Çarpışma Noktası' etiketi."""
    x0, y0 = kamera.izdusum((nokta[0], nokta[1], 16.0))
    if dt < 0.2:
        _parlama(img, x0, y0, (36 + 300 * dt) * S, 230 * (1 - dt / 0.2))
    g = 900 * S
    for vx, vy, omur, renk, gecikme in KIVILCIMLAR:
        tp = dt - gecikme
        if not 0 < tp < omur:
            continue
        t0 = max(0.0, tp - 0.035)
        a = (x0 + vx * t0, y0 + vy * t0 + 0.5 * g * t0 * t0)
        b = (x0 + vx * tp, y0 + vy * tp + 0.5 * g * tp * tp)
        d.line([a, b], fill=renk, width=max(1, int(2.6 * S * (1 - tp / omur)) + 1))
    if dt < 0.25:
        return
    p1 = kamera.izdusum((nokta[0] + kamera.r[0] * 72, nokta[1] + kamera.r[1] * 72, 16.0))
    R = math.dist((x0, y0), p1) * (1.35 - 0.35 * _ease((dt - 0.25) / 0.3))
    d.ellipse([x0 - R, y0 - R, x0 + R, y0 + R], outline=KIRMIZI, width=int(3.5 * S))
    f = _font(15 * S, True)
    metin = "Çarpışma Noktası"
    gen, yuk = d.textlength(metin, font=f) + 14 * S, 26 * S
    ax, ay = x0 + R * 0.7, y0 - R * 0.7
    kx = ax + 10 * S
    if kx + gen > kamera.w - 10 * S:              # sağa sığmazsa sola aç
        ax = x0 - R * 0.7
        kx = ax - 10 * S - gen
    ky = max(34 * S, ay - yuk - 8 * S)
    d.line([(ax, ay), (kx + (0 if kx > ax else gen), ky + yuk / 2)], fill=KIRMIZI, width=int(2.5 * S))
    d.rectangle([kx, ky, kx + gen, ky + yuk], fill=KIRMIZI)
    d.text((kx + 7 * S, ky + yuk / 2), metin, font=f, fill=(255, 255, 255), anchor="lm")


def _baslik_ciz(d, sahne: Sahne, genislik):
    kalin, ince = baslik_metni(sahne)
    h = 30 * S
    d.rectangle([0, 0, genislik, h], fill=(226, 228, 230))
    d.line([(0, h), (genislik, h)], fill=(160, 162, 166), width=S)
    f1, f2 = _font(16 * S, True), _font(16 * S)
    d.text((12 * S, h / 2), kalin, font=f1, fill=(26, 28, 32), anchor="lm")
    if ince:
        d.text((12 * S + d.textlength(kalin, font=f1) + 6 * S, h / 2), ince, font=f2, fill=(44, 46, 50), anchor="lm")


# ----------------------------------------------------------------------------
# Animasyon
# ----------------------------------------------------------------------------
class Animasyon3B:
    """Sahnenin 3D animasyonu; kare(t) ile istenen anın görüntüsü (W x H) alınır."""

    def __init__(self, sahne: Sahne, fps: int = FPS):
        self.sahne, self.fps = sahne, fps
        self.araclar = {a.etiket: a for a in sahne.araclar}
        zam = zamanlama_bul(sahne)
        if not zam:
            raise SahneHatasi("Bu sahnede araçlar temas etmiyor. Yön, şerit ve manevra seçimlerini kontrol edin.")
        self.zam = zam
        self.yor = {e: yorunge_olustur(sahne, self.araclar[e], zam["mesafe"][e])[0] for e in ("A", "B")}
        self.giris, self.sure = zaman_plani(zam["t"])
        self.n = int(round(self.sure * fps))
        self.kamera_suresi = max(0.6, self.giris + zam["t"] + 0.3)
        self.bas, self.son = kamera_plani(sahne, zam["nokta"], [self.yor[e].poz(0.0)[0] for e in ("A", "B")])
        sinirlar = [_zemin_sinirlari(self._kamera_ayari(t).kamera())
                    for t in [self.sure * i / 8 for i in range(9)]]
        self.sinir = (max(CX - 1900, min(s[0] for s in sinirlar)), max(CY - 1700, min(s[1] for s in sinirlar)),
                      min(CX + 1900, max(s[2] for s in sinirlar)), min(CY + 1300, max(s[3] for s in sinirlar)))
        self.doku = zemin_dokusu(sahne, self.sinir, zam["nokta"])

    def _kamera_ayari(self, tv):
        sonra = max(0.0, tv - self.kamera_suresi) / max(1.0, self.sure - self.kamera_suresi)
        return _ara_ayar(self.bas, self.son, tv / self.kamera_suresi, ek_yaklasma=0.06 * min(1.0, sonra))

    def _yol(self, e, tv):
        return _yol_al(self.zam["hiz"][e], tv - self.giris, self.zam["t"])

    def _zemin(self, kamera):
        X0, Y0 = self.sinir[0], self.sinir[1]
        ekran_dunya = _carp3(kamera.zemin_matrisi(), [[1 / DOKU, 0, X0], [0, 1 / DOKU, Y0], [0, 0, 1]])
        m = _ters3(ekran_dunya)
        k = m[2][2]
        katsayi = (m[0][0] / k, m[0][1] / k, m[0][2] / k, m[1][0] / k, m[1][1] / k, m[1][2] / k, m[2][0] / k,
                   m[2][1] / k)
        return self.doku.transform((kamera.w, kamera.h), Image.PERSPECTIVE, katsayi, Image.BILINEAR, fillcolor=BLOK)

    def kare(self, tv):
        kamera = self._kamera_ayari(tv).kamera()
        img = self._zemin(kamera)
        d = ImageDraw.Draw(img)
        durum = []
        for e in ("A", "B"):
            s = self._yol(e, tv)
            merkez, aci = _poz(self.yor[e], s)
            renk = _renk(self.araclar[e].renk_hex)
            _iz_ciz(d, kamera, self.yor[e], self._yol(e, 0.0), s, _parlat(renk, 0.2))
            durum.append((e, merkez, aci))

        golge = Image.new("L", img.size, 0)
        gd = ImageDraw.Draw(golge)
        for _, merkez, aci in durum:
            gd.polygon([kamera.izdusum((x, y, 0)) for x, y in arac_golgesi(merkez, aci)], fill=120)
        img.paste((18, 20, 22), (0, 0), golge)
        for e, merkez, aci in sorted(durum, key=lambda a: -kamera.derinlik((a[1][0], a[1][1], 0))):
            for yuzler, m in arac_katilari(merkez, aci, self.araclar[e].renk_hex):
                _ciz_yuzler(d, kamera, _gorunur_yuzler(kamera, yuzler, m))

        dt = tv - self.giris - self.zam["t"]
        if dt >= 0:
            _carpisma_ciz(img, d, kamera, self.zam["nokta"], dt)
        for e, konum in _etiket_konumlari(kamera, durum).items():
            _etiket_ciz(d, konum, e, _renk(self.araclar[e].renk_hex))
        _baslik_ciz(d, self.sahne, kamera.w)
        return img.resize((W, H), Image.LANCZOS)


def render_video_3b(sahne: Sahne, cikti: str, fps: int = FPS):
    """Adli animasyon tarzındaki 3D videoyu yazar; süresini (s) döndürür (tam saniye, en çok 10)."""
    anim = Animasyon3B(sahne, fps)
    gecici = cikti + ".tmp.mp4"
    ff = subprocess.Popen(
        [_ffmpeg_yolu(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", gecici],
        stdin=subprocess.PIPE)
    try:
        for i in range(anim.n):
            ff.stdin.write(anim.kare(i / fps).tobytes())
    finally:
        ff.stdin.close()
        ff.wait()
    if ff.returncode != 0:
        raise SahneHatasi("3D video kodlanamadı (ffmpeg hatası).")
    os.replace(gecici, cikti)
    return round(anim.n / fps, 2)
