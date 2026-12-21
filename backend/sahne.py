"""
sahne.py — Kaza sahnesi şeması ve deterministik 90° kuşbakışı video üretimi.

Gemini yalnızca SINIFLANDIRMA yapar: hangi yollar var, hangi yön, hangi şerit,
hangi manevra, tutanaktaki temas bölgesi. Yörünge, zamanlama ve ilk temas anı
bu modülde kodla hesaplanır. Aynı sahne her zaman aynı videoyu verir ve
hesaplanan temas bölgeleri tutanağın 7. bölümüyle karşılaştırılır.
"""
from __future__ import annotations

import math
import os
import shutil
import subprocess
from itertools import product
from typing import Literal, Optional

from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, Field, model_validator
from shapely.geometry import Polygon
from shapely.ops import nearest_points

# ----------------------------------------------------------------------------
# 1) Şema — Gemini'ye response_schema olarak verilir, arayüz formu da bunu kullanır
# ----------------------------------------------------------------------------
Yon = Literal["sola", "saga", "yukari", "asagi"]
Kol = Literal["ust", "alt", "sol", "sag"]
Manevra = Literal["duz", "saga_don", "sola_don", "serit_degistir_sola", "serit_degistir_saga", "duruyor"]
TemasBolgesi = Literal[
    "on_sol", "on_orta", "on_sag", "sol_yan", "sag_yan", "arka_sol", "arka_orta", "arka_sag",
]

VARSAYILAN_RENK = {"A": "#d64545", "B": "#2f6fd6"}
YON_KOL = {"yukari": "ust", "asagi": "alt", "sola": "sol", "saga": "sag"}
TERS_YON = {"yukari": "asagi", "asagi": "yukari", "sola": "saga", "saga": "sola"}
EKSEN_YONLERI = {"yatay": ("sola", "saga"), "dikey": ("yukari", "asagi")}


class SahneHatasi(ValueError):
    """Sahne çizilemiyor veya araçlar temas etmiyor."""


class Yol(BaseModel):
    ad: str = Field(description="Yolun adı (örn. 'Ergenekon Cd.'). Kişisel veri yazma.")
    eksen: Literal["yatay", "dikey"] = Field(description="Yolun krokide çizildiği eksen")
    tek_yon: bool = Field(description="Bu yoldaki tüm oklar aynı yönü gösteriyorsa true")
    akis_yonu: Optional[Yon] = Field(None, description="Tek yönlü yolda okların gösterdiği yön, çift yönlüde null")
    serit_sayisi: int = Field(2, description="Krokide çizilen toplam şerit sayısı (1-4)")


class Arac(BaseModel):
    etiket: Literal["A", "B"]
    marka_model: str = Field(description="Tutanaktaki marka-model, plaka yazma")
    yol: str = Field(description="Aracın kazadan hemen önce bulunduğu yolun adı (yollar listesindeki ad)")
    yon: Yon = Field(description="Krokide araç kutusunun içindeki okun gösterdiği yön")
    serit: int = Field(0, description="Bu yöndeki şeritler arasında, krokide üstten/soldan sayılan sıra (0'dan başlar)")
    manevra: Manevra = Field(description="Kazadan hemen önceki manevra")
    hatali_serite_giris: bool = Field(False, description="Dönüşte veya şerit değiştirirken karşı yön şeridine girdiyse true")
    tutanak_temas: TemasBolgesi = Field(description="Tutanak 7. bölümde bu aracın şeklindeki darbe okunun yeri")
    renk_hex: Optional[str] = Field(None, description="Boş bırak; renk kodla atanır")


class Sahne(BaseModel):
    kroki_gozlemi: str = Field("", description="Önce krokide gördüklerini kısaca yaz (yollar, oklar, araç kutuları)")
    kavsak_kollari: list[Kol] = Field(
        default_factory=lambda: ["ust", "alt", "sol", "sag"],
        description="Kavşağın krokide var olan kolları. Dört yol: hepsi. T kavşak: 3 kol. Düz yol: 2 kol.",
    )
    yollar: list[Yol] = Field(description="Krokideki 1 veya 2 yol (en fazla bir yatay, bir dikey)")
    araclar: list[Arac] = Field(description="A ve B araçları")
    olay_ozeti: str = Field("", description="Tek cümlelik olay özeti, kişisel veri olmadan")

    @model_validator(mode="after")
    def _tutarlilik(self):
        """Kural tabanlı doğrulama: LLM çıktısındaki iç çelişkileri yakalar."""
        if not 1 <= len(self.yollar) <= 2:
            raise ValueError("Sahnede 1 veya 2 yol olmalı.")
        adlar = [y.ad.strip() for y in self.yollar]
        if any(not a for a in adlar) or len(set(adlar)) != len(adlar):
            raise ValueError("Yol adları boş olamaz ve birbirinden farklı olmalı.")
        eksenler = [y.eksen for y in self.yollar]
        if len(set(eksenler)) != len(eksenler):
            raise ValueError("İki yol varsa biri yatay, biri dikey olmalı.")
        for y in self.yollar:
            if not 1 <= y.serit_sayisi <= 4:
                raise ValueError(f"{y.ad}: şerit sayısı 1 ile 4 arasında olmalı.")
            if y.tek_yon:
                if y.akis_yonu not in EKSEN_YONLERI[y.eksen]:
                    raise ValueError(f"{y.ad}: tek yönlü yolun akış yönü {y.eksen} eksene uygun olmalı.")
            else:
                y.akis_yonu = None
                if y.serit_sayisi % 2:
                    raise ValueError(f"{y.ad}: çift yönlü yolun şerit sayısı çift olmalı.")

        kollar = list(dict.fromkeys(self.kavsak_kollari))
        if len(self.yollar) == 1:
            kollar = ["sol", "sag"] if self.yollar[0].eksen == "yatay" else ["ust", "alt"]
        else:
            if not {"sol", "sag"} & set(kollar) or not {"ust", "alt"} & set(kollar) or len(kollar) < 3:
                raise ValueError("İki yollu kavşakta en az 3 kol olmalı (her yoldan en az biri).")
        self.kavsak_kollari = kollar

        if sorted(a.etiket for a in self.araclar) != ["A", "B"]:
            raise ValueError("Sahnede tam olarak A ve B araçları olmalı.")
        yollar = {y.ad: y for y in self.yollar}
        for a in self.araclar:
            if a.yol not in yollar:
                raise ValueError(f"{a.etiket} aracı tanımsız yolda: {a.yol}")
            y = yollar[a.yol]
            if a.yon not in EKSEN_YONLERI[y.eksen]:
                raise ValueError(f"{a.etiket}: '{a.yon}' yönü {y.eksen} çizilen {y.ad} ile çelişiyor.")
            if y.tek_yon and a.yon != y.akis_yonu:
                raise ValueError(f"{a.etiket}: tek yönlü {y.ad} üzerinde ters yönde gidiyor.")
            ayni = [o for o, d in seritler(y) if d == a.yon]
            if not ayni:
                raise ValueError(f"{a.etiket}: {y.ad} üzerinde '{a.yon}' yönünde şerit yok.")
            if a.serit >= len(ayni) or a.serit < 0:
                raise ValueError(f"{a.etiket}: {y.ad} üzerinde bu yönde {len(ayni)} şerit var.")
            if YON_KOL[TERS_YON[a.yon]] not in kollar:
                raise ValueError(f"{a.etiket}: krokide aracın geldiği yol kolu ({YON_KOL[TERS_YON[a.yon]]}) yok.")
            if a.manevra in ("saga_don", "sola_don"):
                if len(self.yollar) < 2:
                    raise ValueError(f"{a.etiket}: dönüş için ikinci bir yol gerekir.")
                if YON_KOL[_donus_yonu(a.yon, a.manevra)] not in kollar:
                    raise ValueError(f"{a.etiket}: dönüşün gideceği yol kolu krokide yok.")
            elif a.manevra in ("duz", "serit_degistir_sola", "serit_degistir_saga"):
                if YON_KOL[a.yon] not in kollar:
                    raise ValueError(f"{a.etiket}: düz devam edeceği yol kolu krokide yok.")
            if a.manevra.startswith("serit_degistir"):
                _serit_degistirme_hedefi(y, a)  # şerit yoksa hata verir
            elif a.hatali_serite_giris and a.manevra not in ("saga_don", "sola_don"):
                raise ValueError(f"{a.etiket}: karşı şeride giriş yalnızca dönüş veya şerit değiştirmede seçilebilir.")
            if a.renk_hex is None or len(a.renk_hex) != 7 or not a.renk_hex.startswith("#"):
                a.renk_hex = VARSAYILAN_RENK[a.etiket]
        if all(a.manevra == "duruyor" for a in self.araclar):
            raise ValueError("En az bir araç hareketli olmalı.")
        return self


# ----------------------------------------------------------------------------
# 2) Geometri
# ----------------------------------------------------------------------------
W, H = 1280, 720
CX, CY = 640, 400
LW = 70                      # şerit genişliği (px)
CAR_L, CAR_W = 74, 36        # araç boyu / eni (px)
VARSAYILAN_HIZ = 165.0       # px/s (tutanakta hız yok; temsili)
YON_VEK = {"saga": (1, 0), "sola": (-1, 0), "asagi": (0, 1), "yukari": (0, -1)}


def _vek_yon(v):
    return {(1, 0): "saga", (-1, 0): "sola", (0, 1): "asagi", (0, -1): "yukari"}[v]


def _donus_yonu(yon, manevra):
    fx, fy = YON_VEK[yon]
    return _vek_yon((-fy, fx) if manevra == "saga_don" else (fy, -fx))


def seritler(yol: Yol):
    """Yolun şeritleri: [(eksenden ofset, yön)], ekranda üst/soldan sıralı.
    Sağdan trafik: yatay yolda üst yarı sola, alt yarı sağa; dikey yolda sol yarı
    aşağı, sağ yarı yukarı akar."""
    n = yol.serit_sayisi
    ofsetler = [(-(n - 1) / 2 + i) * LW for i in range(n)]
    if yol.tek_yon:
        return [(o, yol.akis_yonu) for o in ofsetler]
    ilk, ikinci = ("sola", "saga") if yol.eksen == "yatay" else ("asagi", "yukari")
    return [(o, ilk if i < n / 2 else ikinci) for i, o in enumerate(ofsetler)]


def _serit_degistirme_hedefi(yol: Yol, arac: Arac):
    fx, fy = YON_VEK[arac.yon]
    sag_eksen = fx if yol.eksen == "yatay" else -fy          # sürücünün sağının ofset eksenindeki işareti
    ayni = sorted(o for o, d in seritler(yol) if d == arac.yon)
    o0 = ayni[min(arac.serit, len(ayni) - 1)]
    o1 = o0 + (sag_eksen if arac.manevra == "serit_degistir_saga" else -sag_eksen) * LW
    hedef = [(o, d) for o, d in seritler(yol) if abs(o - o1) < 1]
    if not hedef:
        raise ValueError(f"{arac.etiket}: değiştirilecek şerit yolda yok.")
    if hedef[0][1] != arac.yon and not arac.hatali_serite_giris:
        raise ValueError(f"{arac.etiket}: hedef şerit karşı yön şeridi; bu durumda 'karşı şeride giriş' işaretlenmeli.")
    return o0, o1


def yari_genislik(yol: Optional[Yol]):
    return yol.serit_sayisi * LW / 2 if yol else 0.0


def _serit_noktasi(yol: Yol, ofset: float, eksen_uzerinde: float):
    return (eksen_uzerinde, CY + ofset) if yol.eksen == "yatay" else (CX + ofset, eksen_uzerinde)


def _bezier(p0, p1, p2, p3, n=60):
    out = []
    for i in range(n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3
        out.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                    a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return out


class Yorunge:
    """Yoğun örneklenmiş çoklu çizgi; yay uzunluğuna göre konum ve yönelim."""

    def __init__(self, noktalar, adim=15.0):
        yogun = [noktalar[0]]
        for a, b in zip(noktalar, noktalar[1:]):
            k = max(1, int(math.dist(a, b) // adim))
            yogun += [(a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k) for i in range(1, k + 1)]
        self.p = yogun
        self.s = [0.0]
        for a, b in zip(yogun, yogun[1:]):
            self.s.append(self.s[-1] + math.dist(a, b))
        self.L = self.s[-1]

    def poz(self, s):
        s = max(0.0, min(s, self.L))
        lo, hi = 0, len(self.s) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self.s[mid] <= s:
                lo = mid
            else:
                hi = mid
        seg = self.s[hi] - self.s[lo] or 1e-9
        t = (s - self.s[lo]) / seg
        a, b = self.p[lo], self.p[hi]
        return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])), math.atan2(b[1] - a[1], b[0] - a[0])


def yorunge_olustur(sahne: Sahne, arac: Arac, baslangic_mesafe: float):
    """(gerçek yörünge, olması gereken yörünge | None)."""
    yollar = {y.ad: y for y in sahne.yollar}
    yol = yollar[arac.yol]
    diger = next((y for y in sahne.yollar if y.ad != arac.yol), None)
    f = YON_VEK[arac.yon]
    ayni_yon = sorted(o for o, d in seritler(yol) if d == arac.yon)
    ofset = ayni_yon[min(arac.serit, len(ayni_yon) - 1)]
    isaret = f[0] if yol.eksen == "yatay" else f[1]
    merkez = CX if yol.eksen == "yatay" else CY
    kenar = yari_genislik(diger)

    def eksen_koord(d):  # kavşak kenarından hareket yönünün tersine d kadar geride
        return merkez + isaret * (-kenar - d)

    baslangic = _serit_noktasi(yol, ofset, eksen_koord(baslangic_mesafe))
    uzak = lambda p, v: (p[0] + v[0] * 2200, p[1] + v[1] * 2200)  # noqa: E731

    if arac.manevra in ("duz", "duruyor"):
        return Yorunge([baslangic, _serit_noktasi(yol, ofset, eksen_koord(-2200))]), None

    if arac.manevra.startswith("serit_degistir"):
        o0, o1 = _serit_degistirme_hedefi(yol, arac)
        P0 = _serit_noktasi(yol, o0, eksen_koord(200))
        P3 = _serit_noktasi(yol, o1, eksen_koord(-80))
        k = 0.45 * math.dist(P0, P3)
        noktalar = [baslangic] + _bezier(P0, (P0[0] + f[0] * k, P0[1] + f[1] * k),
                                        (P3[0] - f[0] * k, P3[1] - f[1] * k), P3) + [uzak(P3, f)]
        return Yorunge(noktalar), None

    yeni_yon = _donus_yonu(arac.yon, arac.manevra)
    yeni = YON_VEK[yeni_yon]
    diger_seritler = seritler(diger)
    dogru = [o for o, d in diger_seritler if d == yeni_yon]
    ters = [o for o, d in diger_seritler if d != yeni_yon]
    if not dogru:
        raise SahneHatasi(f"{arac.etiket}: dönülen {diger.ad} üzerinde '{yeni_yon}' yönünde şerit yok.")
    sag_vek = (-yeni[1], yeni[0])

    def kaldirima_yakinlik(o):
        return o * (sag_vek[0] + sag_vek[1])

    # Sağa dönüşte kaldırıma en yakın, sola dönüşte merkeze en yakın doğru şerit
    dogru_ofset = (max if arac.manevra == "saga_don" else min)(dogru, key=kaldirima_yakinlik)
    hatali = arac.hatali_serite_giris and ters
    hedef_ofset = min(ters, key=lambda o: abs(o - dogru_ofset)) if hatali else dogru_ofset

    def donus(hedef):
        # Sola dönüşte araç kavşağın ortasına kadar ilerleyip döner; sağa dönüş daha erken başlar.
        sola = arac.manevra == "sola_don"
        E = _serit_noktasi(yol, ofset, eksen_koord(0 if sola else 20))
        cikis_merkez = CY if diger.eksen == "dikey" else CX
        yeni_isaret = yeni[1] if diger.eksen == "dikey" else yeni[0]
        X = _serit_noktasi(diger, hedef, cikis_merkez + yeni_isaret * (yari_genislik(yol) + 70))
        k1 = (1.1 if sola else 0.8) * abs((X[0] - E[0]) if yol.eksen == "yatay" else (X[1] - E[1]))
        k2 = 0.45 * abs((X[1] - E[1]) if yol.eksen == "yatay" else (X[0] - E[0]))
        P1 = (E[0] + f[0] * k1, E[1] + f[1] * k1)
        P2 = (X[0] - yeni[0] * k2, X[1] - yeni[1] * k2)
        return [baslangic] + _bezier(E, P1, P2, X) + [uzak(X, yeni)]

    gercek = Yorunge(donus(hedef_ofset))
    olmasi_gereken = Yorunge(donus(dogru_ofset)) if hedef_ofset != dogru_ofset else None
    return gercek, olmasi_gereken


def arac_poligonu(merkez, aci):
    fx, fy = math.cos(aci), math.sin(aci)
    rx, ry = -fy, fx                       # sürücünün sağı (ekranda y aşağı)
    hl, hw = CAR_L / 2, CAR_W / 2
    return [
        (merkez[0] + fx * hl - rx * hw, merkez[1] + fy * hl - ry * hw),   # ön sol
        (merkez[0] + fx * hl + rx * hw, merkez[1] + fy * hl + ry * hw),   # ön sağ
        (merkez[0] - fx * hl + rx * hw, merkez[1] - fy * hl + ry * hw),   # arka sağ
        (merkez[0] - fx * hl - rx * hw, merkez[1] - fy * hl - ry * hw),   # arka sol
    ]


def temas_bolgesi(nokta, merkez, aci):
    fx, fy = math.cos(aci), math.sin(aci)
    rx, ry = -fy, fx
    dx, dy = nokta[0] - merkez[0], nokta[1] - merkez[1]
    u = (dx * fx + dy * fy) / (CAR_L / 2)
    v = (dx * rx + dy * ry) / (CAR_W / 2)
    yan = "sol" if v < -0.33 else ("sag" if v > 0.33 else "orta")
    if u > 0.5:
        return f"on_{yan}"
    if u < -0.5:
        return f"arka_{yan}"
    return {"sol": "sol_yan", "sag": "sag_yan"}.get(yan, "on_orta")


# ----------------------------------------------------------------------------
# 3) Zamanlama araması ve ilk temas
# ----------------------------------------------------------------------------
def _simule_et(yor, hiz, t_max, dt=1 / 300):
    t = 0.0
    while t <= t_max:
        pozlar = {e: yor[e].poz(hiz[e] * t) for e in ("A", "B")}
        PA, PB = (Polygon(arac_poligonu(*pozlar[e])) for e in ("A", "B"))
        if PA.intersects(PB):
            kesit = PA.intersection(PB)
            nokta = kesit.centroid if not kesit.is_empty else nearest_points(PA, PB)[0]
            return t, (nokta.x, nokta.y), pozlar
        t += dt
    return None


KOMSU_BOLGE = {
    "on_sol": {"on_orta", "sol_yan"}, "on_sag": {"on_orta", "sag_yan"}, "on_orta": {"on_sol", "on_sag"},
    "sol_yan": {"on_sol", "arka_sol"}, "sag_yan": {"on_sag", "arka_sag"},
    "arka_sol": {"arka_orta", "sol_yan"}, "arka_sag": {"arka_orta", "sag_yan"}, "arka_orta": {"arka_sol", "arka_sag"},
}


def bolge_puani(hesaplanan, beklenen):
    """Tam eşleşme 1, komşu bölge 0.5 (elle çizilen oklar kesin değildir)."""
    if hesaplanan == beklenen:
        return 1.0
    return 0.5 if hesaplanan in KOMSU_BOLGE[beklenen] else 0.0


def _sonuc(t, nokta, pozlar, hiz, beklenen, mesafe):
    bolge = {e: temas_bolgesi(nokta, *pozlar[e]) for e in ("A", "B")}
    skor = sum(bolge_puani(bolge[e], beklenen[e]) for e in ("A", "B"))
    return dict(skor=skor, hiz=dict(hiz), t=t, nokta=nokta, bolge=bolge, mesafe=mesafe)


def gorunur_mesafe(sahne: Sahne, arac: Arac):
    """Aracın t=0'da ekranda görünebileceği en büyük başlangıç mesafesi."""
    yatay = next((y for y in sahne.yollar if y.eksen == "yatay"), None)
    dikey = next((y for y in sahne.yollar if y.eksen == "dikey"), None)
    hy, hd = yari_genislik(yatay), yari_genislik(dikey)
    gelis = YON_KOL[TERS_YON[arac.yon]]
    bos = {"sag": W - (CX + hd), "sol": CX - hd, "ust": CY - hy - 44, "alt": H - (CY + hy) - 46}[gelis]
    return max(40.0, bos - CAR_L / 2 - 8)


def _mesafeler(sahne, arac, adaylar):
    ust = gorunur_mesafe(sahne, arac)
    return list(dict.fromkeys(min(d, ust) for d in adaylar))


def zamanlama_bul(sahne: Sahne):
    """İlk temasın tutanaktaki temas bölgeleriyle (7. bölüm) uyuştuğu
    başlangıç konumu ve hız kombinasyonunu arar."""
    araclar = {a.etiket: a for a in sahne.araclar}
    beklenen = {e: araclar[e].tutanak_temas for e in ("A", "B")}
    duran = [e for e in ("A", "B") if araclar[e].manevra == "duruyor"]
    en_iyi = None

    if duran:  # biri bekliyor: hareketli araç sabit hızla gelir
        d = duran[0]
        m = "B" if d == "A" else "A"
        for md in _mesafeler(sahne, araclar[m], (470, 300, 200)):
            mesafe = {d: 12, m: md}
            yor = {e: yorunge_olustur(sahne, araclar[e], mesafe[e])[0] for e in ("A", "B")}
            hiz = {d: 0.0, m: VARSAYILAN_HIZ}
            r = _simule_et(yor, hiz, yor[m].L / VARSAYILAN_HIZ)
            if r:
                sonuc = _sonuc(*r, hiz, beklenen, mesafe)
                if en_iyi is None or sonuc["skor"] > en_iyi["skor"]:
                    en_iyi = sonuc
                if sonuc["skor"] == 2:
                    break
        return en_iyi

    # İkisi de hareketli: B sabit hızla ilerler, A'nın hızı temas anına göre hesaplanır.
    for dA, dB in product(_mesafeler(sahne, araclar["A"], (250, 470, 170, 350)),
                          _mesafeler(sahne, araclar["B"], (470, 250, 350))):
        mesafe = {"A": dA, "B": dB}
        yor = {e: yorunge_olustur(sahne, araclar[e], mesafe[e])[0] for e in ("A", "B")}
        sb = 4.0
        while sb < yor["B"].L - 2150:
            PB = Polygon(arac_poligonu(*yor["B"].poz(sb)))
            ust = int(min(yor["A"].L, dA + 700))
            sa = next((s for s in range(0, ust, 3) if Polygon(arac_poligonu(*yor["A"].poz(s))).intersects(PB)), None)
            if sa is not None and sa > 6:
                t_hedef = sb / VARSAYILAN_HIZ
                va = (sa - 3) / t_hedef
                if 35 <= va <= 420:
                    hiz = {"A": va, "B": VARSAYILAN_HIZ}
                    r = _simule_et(yor, hiz, t_hedef + 0.4)
                    if r:
                        sonuc = _sonuc(*r, hiz, beklenen, mesafe)
                        if en_iyi is None or sonuc["skor"] > en_iyi["skor"]:
                            en_iyi = sonuc
                        if sonuc["skor"] == 2:
                            return en_iyi
            sb += 5.0
    return _izgara_ara(sahne, araclar, beklenen, en_iyi)


def _izgara_ara(sahne, araclar, beklenen, en_iyi):
    """Yedek arama: yan temas gibi durumlarda başlangıç mesafesi ve A hızı ızgarası."""
    for dA, dB in product(_mesafeler(sahne, araclar["A"], (250, 170, 350, 470)),
                          _mesafeler(sahne, araclar["B"], (470, 350, 250))):
        mesafe = {"A": dA, "B": dB}
        yor = {e: yorunge_olustur(sahne, araclar[e], mesafe[e])[0] for e in ("A", "B")}
        for va in range(40, 401, 12):
            hiz = {"A": float(va), "B": VARSAYILAN_HIZ}
            t_max = min((mesafe[e] + 700) / hiz[e] for e in ("A", "B"))
            r = _simule_et(yor, hiz, t_max, dt=1 / 150)
            if r and r[0] > 0.3:
                sonuc = _sonuc(*r, hiz, beklenen, mesafe)
                if en_iyi is None or sonuc["skor"] > en_iyi["skor"]:
                    en_iyi = sonuc
                if sonuc["skor"] == 2:
                    return en_iyi
    return en_iyi


# ----------------------------------------------------------------------------
# 4) Çizim
# ----------------------------------------------------------------------------
S = 2  # süper örnekleme
_FONT_ADAYLARI = {
    False: ["DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"],
    True: ["DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
           "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf",
           "/System/Library/Fonts/Supplemental/Arial Bold.ttf"],
}
_font_onbellek = {}


def F(size, bold=False):
    anahtar = (size, bold)
    if anahtar not in _font_onbellek:
        for aday in _FONT_ADAYLARI[bold]:
            try:
                _font_onbellek[anahtar] = ImageFont.truetype(aday, size * S)
                break
            except OSError:
                continue
        else:
            _font_onbellek[anahtar] = ImageFont.load_default(size * S)
    return _font_onbellek[anahtar]


def sc(p):
    return (p[0] * S, p[1] * S)


def _renk(hex_kod, alfa=None):
    r = tuple(int(hex_kod[k:k + 2], 16) for k in (1, 3, 5))
    return r + (alfa,) if alfa is not None else r


def _ok_ciz(d, merkez, yon, renk=(235, 235, 235)):
    fx, fy = YON_VEK[yon]
    rx, ry = -fy, fx
    x, y = merkez
    govde = [(x - fx * 22 - rx * 3, y - fy * 22 - ry * 3), (x + fx * 6 - rx * 3, y + fy * 6 - ry * 3),
             (x + fx * 6 + rx * 3, y + fy * 6 + ry * 3), (x - fx * 22 + rx * 3, y - fy * 22 + ry * 3)]
    uc = [(x + fx * 22, y + fy * 22), (x + fx * 4 - rx * 11, y + fy * 4 - ry * 11),
          (x + fx * 4 + rx * 11, y + fy * 4 + ry * 11)]
    d.polygon([sc(p) for p in govde], fill=renk)
    d.polygon([sc(p) for p in uc], fill=renk)


def _kesik_cizgi(d, a, b, renk, kalinlik=3, uzun=18, bosluk=14):
    L = math.dist(a, b)
    if L <= 0:
        return
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    s = 0.0
    while s < L:
        e = min(s + uzun, L)
        d.line([sc((a[0] + ux * s, a[1] + uy * s)), sc((a[0] + ux * e, a[1] + uy * e))], fill=renk, width=kalinlik * S)
        s += uzun + bosluk


def zemin_ciz(sahne: Sahne):
    img = Image.new("RGB", (W * S, H * S), (196, 201, 194))
    d = ImageDraw.Draw(img)
    yatay = next((y for y in sahne.yollar if y.eksen == "yatay"), None)
    dikey = next((y for y in sahne.yollar if y.eksen == "dikey"), None)
    hy, hd = yari_genislik(yatay), yari_genislik(dikey)
    kollar = set(sahne.kavsak_kollari)
    k = 16  # kaldırım
    kaldirim, asfalt = (214, 214, 208), (72, 76, 82)

    # Kol dikdörtgenleri: (x1, y1, x2, y2)
    parcalar = []
    if yatay:
        if "sol" in kollar:
            parcalar.append(("sol", (0, CY - hy, CX - hd, CY + hy)))
        if "sag" in kollar:
            parcalar.append(("sag", (CX + hd, CY - hy, W, CY + hy)))
    if dikey:
        if "ust" in kollar:
            parcalar.append(("ust", (CX - hd, 0, CX + hd, CY - hy)))
        if "alt" in kollar:
            parcalar.append(("alt", (CX - hd, CY + hy, CX + hd, H)))
    kutu = (CX - hd, CY - hy, CX + hd, CY + hy)

    for kol, (x1, y1, x2, y2) in parcalar:
        if kol in ("sol", "sag"):
            d.rectangle([sc((x1, y1 - k)), sc((x2, y2 + k))], fill=kaldirim)
        else:
            d.rectangle([sc((x1 - k, y1)), sc((x2 + k, y2))], fill=kaldirim)
    if yatay and dikey:
        d.rectangle([sc((kutu[0] - k, kutu[1] - k)), sc((kutu[2] + k, kutu[3] + k))], fill=kaldirim)
    for _, (x1, y1, x2, y2) in parcalar:
        d.rectangle([sc((x1, y1)), sc((x2, y2))], fill=asfalt)
    if yatay and dikey:
        d.rectangle([sc(kutu[:2]), sc(kutu[2:])], fill=asfalt)

    # Şerit çizgileri ve yön okları (kavşak kutusunda kesilir)
    for kol, (x1, y1, x2, y2) in parcalar:
        yol = yatay if kol in ("sol", "sag") else dikey
        for i in range(1, yol.serit_sayisi):
            merkez_cizgisi = (not yol.tek_yon) and i == yol.serit_sayisi // 2
            if yol.eksen == "yatay":
                y = CY - hy + i * LW
                a, b = (x1 + 4, y), (x2 - 4, y)
            else:
                x = CX - hd + i * LW
                a, b = (x, y1 + 4), (x, y2 - 4)
            if merkez_cizgisi:
                _kesik_cizgi(d, a, b, (240, 200, 60), kalinlik=4, uzun=24, bosluk=10)
            else:
                _kesik_cizgi(d, a, b, (235, 235, 235))
        for o, yon in seritler(yol):
            if yol.eksen == "yatay":
                for x in (x1 + 0.25 * (x2 - x1), x1 + 0.7 * (x2 - x1)):
                    _ok_ciz(d, (x, CY + o), yon)
            else:
                for y in ((y1 + 0.3 * (y2 - y1),) if (y2 - y1) < 250 else (y1 + 0.25 * (y2 - y1), y1 + 0.7 * (y2 - y1))):
                    _ok_ciz(d, (CX + o, y), yon)

    # Yol adları
    def etiket(yol):
        return f"{yol.ad}  ({'tek yön' if yol.tek_yon else 'çift yön'})"
    if yatay:
        x = 24 if "sol" in kollar else CX + hd + k + 24
        d.text(sc((x, CY - hy - k - 32)), etiket(yatay), font=F(18, True), fill=(40, 44, 48))
    if dikey:
        y = 140 if "ust" in kollar else CY + hy + k + 40
        d.text(sc((CX + hd + k + 10, y)), dikey.ad, font=F(18, True), fill=(40, 44, 48))
        d.text(sc((CX + hd + k + 10, y + 26)), f"({'tek yön' if dikey.tek_yon else 'çift yön'})",
               font=F(15), fill=(40, 44, 48))
    return img


def _arac_ciz(d, merkez, aci, renk_hex, etiket):
    renk = _renk(renk_hex)
    koyu = tuple(int(c * 0.55) for c in renk)
    d.polygon([sc(p) for p in arac_poligonu(merkez, aci)], fill=renk, outline=(20, 20, 20), width=2 * S)
    fx, fy = math.cos(aci), math.sin(aci)
    rx, ry = -fy, fx

    def nokta(u, v):  # u: boyuna (-1 arka..1 ön), v: enine (-1 sol..1 sağ)
        return (merkez[0] + fx * u * CAR_L / 2 + rx * v * CAR_W / 2,
                merkez[1] + fy * u * CAR_L / 2 + ry * v * CAR_W / 2)

    d.polygon([sc(p) for p in (nokta(0.62, -0.78), nokta(0.62, 0.78), nokta(0.28, 0.68), nokta(0.28, -0.68))], fill=koyu)
    d.polygon([sc(p) for p in (nokta(-0.55, -0.7), nokta(-0.55, 0.7), nokta(-0.75, 0.75), nokta(-0.75, -0.75))], fill=koyu)
    for v in (-0.7, 0.7):  # farlar
        p = nokta(0.96, v)
        d.ellipse([sc((p[0] - 3, p[1] - 3)), sc((p[0] + 3, p[1] + 3))], fill=(255, 236, 150))
    d.ellipse([sc((merkez[0] - 12, merkez[1] - 12)), sc((merkez[0] + 12, merkez[1] + 12))], fill=(255, 255, 255))
    d.text(sc((merkez[0], merkez[1] + 1)), etiket, font=F(15, True), fill=(20, 20, 20), anchor="mm")


BOLGE_TR = {"on_sol": "sol ön", "on_orta": "ön orta", "on_sag": "sağ ön", "sol_yan": "sol yan",
            "sag_yan": "sağ yan", "arka_sol": "sol arka", "arka_orta": "arka orta", "arka_sag": "sağ arka"}
MANEVRA_TR = {"duz": "düz", "saga_don": "sağa dönüyor", "sola_don": "sola dönüyor",
              "serit_degistir_sola": "sola şerit değiştiriyor", "serit_degistir_saga": "sağa şerit değiştiriyor",
              "duruyor": "duruyor"}
YON_TR = {"sola": "sola", "saga": "sağa", "yukari": "yukarı", "asagi": "aşağı"}


def arac_ozeti(a: Arac):
    ek = " (karşı şeride giriyor)" if a.hatali_serite_giris else ""
    return f"{a.yol}, {YON_TR[a.yon]}, {MANEVRA_TR[a.manevra]}{ek}"


def _kirp(p, pay=60):
    return [q for q in p if -pay < q[0] < W + pay and -pay < q[1] < H + pay]


def _yorunge_izleri(d, sahne, yor, dogru_yollar):
    for yd in dogru_yollar:
        pts = _kirp(yd.p)
        for a, b in zip(pts, pts[1:]):
            d.line([sc(a), sc(b)], fill=(70, 210, 110, 235), width=4 * S)
    for a in sahne.araclar:
        d.line([sc(p) for p in _kirp(yor[a.etiket].p)], fill=_renk(a.renk_hex, 140), width=3 * S)


def _ust_bant(d, sahne, baslik, sag_metin):
    d.rectangle([sc((0, 0)), sc((W, 44))], fill=(15, 18, 22, 215))
    d.text(sc((16, 11)), baslik, font=F(18, True), fill=(255, 255, 255))
    d.text(sc((W - 16, 13)), sag_metin, font=F(16), fill=(200, 205, 210), anchor="ra")
    lx = 760
    for a in sorted(sahne.araclar, key=lambda x: x.etiket):
        d.rectangle([sc((lx, 16)), sc((lx + 14, 30))], fill=_renk(a.renk_hex))
        d.text(sc((lx + 20, 13)), f"{a.etiket} · {a.marka_model[:18]}", font=F(15), fill=(230, 230, 230))
        lx += 190


def _alt_bant(d, metin, renk):
    d.rectangle([sc((0, H - 46)), sc((W, H))], fill=renk)
    d.text(sc((W / 2, H - 23)), metin, font=F(15, True), fill=(255, 255, 255), anchor="mm")


def _dogru_yol_lejanti(d):
    d.rounded_rectangle([sc((14, H - 92)), sc((330, H - 60))], radius=6 * S, fill=(255, 255, 255, 225))
    d.line([sc((26, H - 76)), sc((60, H - 76))], fill=(70, 210, 110, 255), width=4 * S)
    d.text(sc((70, H - 86)), "Olması gereken dönüş yolu", font=F(14), fill=(30, 50, 40))


def onizleme_ciz(sahne: Sahne, cikti_png: str):
    """Hızlı statik önizleme: araçların başlangıç konumu ve izleyecekleri yol."""
    araclar = {a.etiket: a for a in sahne.araclar}
    mesafe = {e: (12 if araclar[e].manevra == "duruyor"
                  else min(250 if e == "A" else 470, gorunur_mesafe(sahne, araclar[e]))) for e in ("A", "B")}
    yor, dogru = {}, []
    for e in ("A", "B"):
        yor[e], yd = yorunge_olustur(sahne, araclar[e], mesafe[e])
        if yd:
            dogru.append(yd)
    img = zemin_ciz(sahne)
    d = ImageDraw.Draw(img, "RGBA")
    _yorunge_izleri(d, sahne, yor, dogru)
    for e in ("A", "B"):
        _arac_ciz(d, *yor[e].poz(0), araclar[e].renk_hex, e)
    _ust_bant(d, sahne, "Sahne önizlemesi · krokiyle karşılaştırın", "")
    if dogru:
        _dogru_yol_lejanti(d)
    _alt_bant(d, f"A: {arac_ozeti(araclar['A'])}   |   B: {arac_ozeti(araclar['B'])}", (15, 18, 22, 210))
    img.resize((W, H), Image.LANCZOS).save(cikti_png)


def _ffmpeg_yolu():
    yol = shutil.which("ffmpeg")
    if yol:
        return yol
    try:
        import imageio_ffmpeg  # pip install imageio-ffmpeg (Windows'ta ayrıca ffmpeg kurmaya gerek kalmaz)
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as hata:  # pragma: no cover
        raise SahneHatasi("ffmpeg bulunamadı. 'pip install imageio-ffmpeg' komutunu çalıştırın.") from hata


def render_video(sahne: Sahne, cikti: str, fps: int = 30):
    """Sahneyi MP4'e çevirir, temas raporunu döndürür."""
    araclar = {a.etiket: a for a in sahne.araclar}
    zam = zamanlama_bul(sahne)
    if not zam:
        raise SahneHatasi("Bu sahnede araçlar temas etmiyor. Yön, şerit ve manevra seçimlerini kontrol edin.")
    uyum = "uyumlu" if zam["skor"] == 2 else ("yakin" if all(
        bolge_puani(zam["bolge"][e], araclar[e].tutanak_temas) > 0 for e in ("A", "B")) else "uyumsuz")
    yor, dogru = {}, []
    for e in ("A", "B"):
        yor[e], yd = yorunge_olustur(sahne, araclar[e], zam["mesafe"][e])
        if yd:
            dogru.append(yd)
    zemin = zemin_ciz(sahne)

    giris, bekle = 1.0, 2.4
    n = int((giris + zam["t"] + bekle) * fps)
    gecici = cikti + ".tmp.mp4"
    ff = subprocess.Popen(
        [_ffmpeg_yolu(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", gecici],
        stdin=subprocess.PIPE)
    try:
        for i in range(n):
            zaman = i / fps
            t = min(max(0.0, zaman - giris), zam["t"])
            img = zemin.copy()
            d = ImageDraw.Draw(img, "RGBA")
            _yorunge_izleri(d, sahne, yor, dogru)
            for e in ("A", "B"):
                _arac_ciz(d, *yor[e].poz(zam["hiz"][e] * t), araclar[e].renk_hex, e)
            carpisti = zaman >= giris + zam["t"]
            if carpisti:
                k = min(1.0, (zaman - giris - zam["t"]) / 0.35)
                x, y = zam["nokta"]
                r = 8 + 18 * k
                d.ellipse([sc((x - r, y - r)), sc((x + r, y + r))], outline=(255, 140, 0, 255), width=3 * S)
                d.ellipse([sc((x - 5, y - 5)), sc((x + 5, y + 5))], fill=(255, 120, 0, 255))
                # temas noktasına yumuşak yakınlaştırma
                k = min(1.0, (zaman - giris - zam["t"] - 0.4) / 0.6)
                k = 0.0 if k < 0 else k * k * (3 - 2 * k)
                z = 1 + 1.6 * k
                if z > 1.001:
                    cw, ch = W / z, H / z
                    x0 = min(max(x - cw / 2, 0), W - cw)
                    y0 = min(max(y - ch / 2, 0), H - ch)
                    img = img.crop((int(x0 * S), int(y0 * S), int((x0 + cw) * S), int((y0 + ch) * S))).resize(
                        (W * S, H * S), Image.BICUBIC)
                    d = ImageDraw.Draw(img, "RGBA")
            _ust_bant(d, sahne, "Kuşbakışı rekonstrüksiyon · deterministik simülasyon", f"t = {t:4.2f} s")
            if dogru:
                _dogru_yol_lejanti(d)
            if not carpisti:
                _alt_bant(d, f"A: {arac_ozeti(araclar['A'])}   |   B: {arac_ozeti(araclar['B'])}", (15, 18, 22, 200))
            else:
                durum, renk = {"uyumlu": ("tutanak 7. bölüm ile UYUMLU", (20, 90, 50, 220)),
                               "yakin": ("tutanakla komşu bölge, kontrol edin", (150, 105, 20, 220)),
                               "uyumsuz": ("tutanak ile UYUMSUZ → kontrol edin", (140, 40, 30, 220))}[uyum]
                _alt_bant(d, f"İlk temas — A: {BOLGE_TR[zam['bolge']['A']]}  ·  B: {BOLGE_TR[zam['bolge']['B']]}   ({durum})", renk)
            ff.stdin.write(img.resize((W, H), Image.LANCZOS).tobytes())
    finally:
        ff.stdin.close()
        ff.wait()
    if ff.returncode != 0:
        raise SahneHatasi("Video kodlanamadı (ffmpeg hatası).")
    os.replace(gecici, cikti)
    return {
        "ilk_temas_s": round(zam["t"], 2),
        "hesaplanan_temas": zam["bolge"],
        "tutanak_temas": {e: araclar[e].tutanak_temas for e in ("A", "B")},
        "uyum": uyum,  # uyumlu | yakin | uyumsuz
    }
