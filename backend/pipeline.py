import os
import re
import time
import json
from PIL import Image
from google import genai
from google.genai import types
from redaction import (
    find_redaction_candidates,
    mask_sensitive_text,
)

os.environ["FLAGS_use_mkldnn"] = "0"
os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
# PaddleOCR istemcisi varsayılan olarak sunucu açılışında bir kez başlatılır.
# OCR_GEC_YUKLE=1 ise ilk kullanımda yüklenir: az RAM'li (ör. 512 MB) sunucuda
# uygulama yine açılır ve OCR gerektirmeyen elle giriş modu çalışır.
if os.getenv("OCR_GEC_YUKLE", "0") == "1":
    class _GecYuklenenOcr:
        def __init__(self):
            self._motor = None

        def ocr(self, *args, **kwargs):
            if self._motor is None:
                from paddleocr import PaddleOCR
                self._motor = PaddleOCR(use_angle_cls=True, lang="tr")
            return self._motor.ocr(*args, **kwargs)

    ocr = _GecYuklenenOcr()
else:
    from paddleocr import PaddleOCR
    ocr = PaddleOCR(use_angle_cls=True, lang="tr")

YEDEK_MODELLER = [
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-4-hydrogen"
]

_VIDEO_TIMING_PATTERN = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(?:seconds?|secs?|s|minutes?|mins?)\b"
    r"|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten)"
    r"\s+(?:seconds?|minutes?)\b"
    r"|\b\d{1,2}:\d{2}\b",
    re.IGNORECASE,
)


def resmi_oku_satirlari(resim_yolu, min_score=0.50):
    print(f"\n[{resim_yolu}] dosyası analiz ediliyor...")

    result = ocr.ocr(resim_yolu)
    satirlar = []

    if not result:
        print("Uyarı: Görselden veri alınamadı.")
        return satirlar

    for res in result:
        if not res:
            continue

        if isinstance(res, dict) and 'rec_texts' in res:
            metinler = res.get('rec_texts', [])
            skorlar = res.get('rec_scores', [])
            kutular = res.get('rec_boxes')
            if kutular is None:
                kutular = res.get('dt_polys')
            if kutular is None:
                kutular = res.get('rec_polys')
            kutular = kutular if kutular is not None else []

            for index, (metin, skor) in enumerate(zip(metinler, skorlar)):
                if float(skor) > min_score:
                    kutu = kutular[index] if index < len(kutular) else None
                    satirlar.append({
                        "text": str(metin),
                        "box": _kutu_sinirlarina_cevir(kutu),
                        "score": float(skor),
                    })

        elif isinstance(res, list):
            for line in res:
                if len(line) >= 2 and isinstance(line[1], (list, tuple)):
                    metin = line[1][0]
                    skor = line[1][1]
                    if float(skor) > min_score:
                        satirlar.append({
                            "text": str(metin),
                            "box": _kutu_sinirlarina_cevir(line[0]),
                            "score": float(skor),
                        })

    return satirlar


def _kutu_sinirlarina_cevir(kutu):
    if kutu is None:
        return None

    try:
        koordinatlar = [float(deger) for nokta in kutu for deger in nokta]
        if len(koordinatlar) == 4:
            x1, y1, x2, y2 = koordinatlar
        else:
            xs = koordinatlar[0::2]
            ys = koordinatlar[1::2]
            x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
        if x2 <= x1 or y2 <= y1:
            return None
        return [int(x1), int(y1), int(x2), int(y2)]
    except (TypeError, ValueError):
        try:
            x1, y1, x2, y2 = [int(deger) for deger in kutu]
            return [x1, y1, x2, y2] if x2 > x1 and y2 > y1 else None
        except (TypeError, ValueError):
            return None


def resmi_okut(resim_yolu):
    return "\n".join(satir["text"] for satir in resmi_oku_satirlari(resim_yolu))


def hassas_metni_maskele(metin, preserve_narrative=False):
    return mask_sensitive_text(metin, preserve_narrative=preserve_narrative)


def hassas_veri_adaylarini_bul(resim_yolu):
    with Image.open(resim_yolu) as image:
        width, height = image.size
    satirlar = resmi_oku_satirlari(resim_yolu, min_score=0.20)
    return find_redaction_candidates(satirlar, width, height)


def tutanagi_jsona_cevir_multimodal(ocr_ham_metin, gorsel_yolu, api_key=None):
    client = genai.Client(api_key=api_key) if api_key else genai.Client()
    tutanak_gorseli = Image.open(gorsel_yolu)

    system_instruction = """
    Sen Türkiye Maddi Hasarlı Trafik Kazası Tespit Tutanaklarını hem el yazısı ifadelerden hem de KAZA KROKİSİ çiziminden analiz eden uzman bir adli kaza rekonstrüksiyon analistisin.

    Sana hem tutanağın fotoğrafı hem de ham OCR metni verilecektir. İkisini birlikte çapraz kontrol ederek aşağıdaki kurallara göre analiz yap:

    1. KROKİ VE METİN ÇAPRAZ DOĞRULAMASI (EN ÖNEMLİ KURAL):
       - Krokideki ok işaretlerine (→) ve şerit çizgilerine dikkatle bak.
       - Eğer krokide her iki aracın önünde hareket oku varsa İKİ ARAÇ DA HAREKETLİDİR; metinde "park yeri" veya "park boşluğu" geçse bile mağdur aracı asla "park halinde duruyor" olarak yazma.
       - Sadece üzerinde hareket oku olmayan, park cebi içinde sabit çizilmiş araçları "park halinde" kabul et.

    2. BAĞIL YÖN SINIFLANDIRMASI (HAREKET VEKTÖRÜNE GÖRE):
       - "karsi_yon": İki araç gidiş-geliş yolda zıt yönlerden gelirken birinin karşı şeride geçmesi (sola dönüş, park boşluğuna yönelme, hatalı sollama vb.) sonucu oluşan çarpışmalar.
       - "ayni_yon": Aynı yönde ilerleyen araçların şerit değiştirme veya arkadan çarpma kazaları.
       - "dik_kesisen_yon": Kavşak veya tali yol çıkışında dik açıyla kesişen araçlar.
       - "park_manevrasi": YALNIZCA araçlardan biri tamamen sabit park halindeyken veya park yerinden çıkış yaparken gerçekleşen temaslar.

    3. TEMAS BÖLGESİ VE ŞEMA DOLDURMA:
       - JSON alanlarına asla şema açıklaması kopyalama. Krokideki çarpışma noktasına ve tutanaktaki hasar kutucuklarına bakarak somut fiziksel bölge yaz (örn: "Sol ön tampon", "Sağ arka kapı").

    Çıktıyı YALNIZCA aşağıdaki JSON yapısında döndür:
    {
      "yol_geometrisi": {
        "yol_tipi": "string",
        "serit_ve_cevre": "string"
      },
      "cevre_kosullari": {
        "hava_durumu": "string",
        "zemin": "string"
      },
      "bagil_yon_iliskisi": "karsi_yon | ayni_yon | dik_kesisen_yon | park_manevrasi",
      "arac_a": {
        "marka_model_tip": "string",
        "renk": "string",
        "hareket_durumu": "hareketli | park_halinde",
        "baslangic_konumu": "string",
        "kaza_oncesi_manevra": "string",
        "temas_bolgesi": "string"
      },
      "arac_b": {
        "marka_model_tip": "string",
        "renk": "string",
        "hareket_durumu": "hareketli | park_halinde",
        "baslangic_konumu": "string",
        "kaza_oncesi_manevra": "string",
        "temas_bolgesi": "string"
      },
      "kronolojik_olay_akisi": "string"
    }
    """

    user_prompt = f"Ekli tutanak görselindeki krokiyi ve ifadeleri, aşağıdaki ham OCR metniyle birleştirerek analiz et:\n\n{ocr_ham_metin}"

    for model_adi in YEDEK_MODELLER:
        try:
            response = client.models.generate_content(
                model=model_adi,
                contents=[tutanak_gorseli, user_prompt],
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    response_mime_type="application/json"
                )
            )
            sonuc_json = json.loads(response.text.strip())
            print(f"✅ Multimodal JSON dönüşümü başarılı (Model: {model_adi})")
            return sonuc_json
        except Exception as e:
            print(f"⚠️ {model_adi} başarısız oldu ({e}). Sonraki modele geçiliyor...")
            time.sleep(2)

    print("❌ Tüm modeller meşgul, tutanak JSON'a çevrilemedi.")
    return None


def create_video_prompt_guvenli(kaza_json, api_key=None):
    client = genai.Client(api_key=api_key) if api_key else genai.Client()

    system_instruction = """
    You create one physically coherent English text-to-video prompt from the supplied accident JSON.

    SOURCE AND ROAD GEOMETRY:
    - Treat yol_geometrisi as the source for road layout and bagil_yon_iliskisi as the relationship between vehicle movements. A relative-direction label must not override a described junction, side road, or road layout.
    - Preserve each vehicle's identity, starting position, movement status, maneuver, and contact area. Keep Vehicle A and Vehicle B distinct and never swap their roles.
    - Follow the stated paths relative to the described road. Do not force a screen direction, lane count, parking area, traffic control, or other road feature that the JSON does not support.
    - If a vehicle's color is unknown, use a simple contrasting color only as a visual stand-in, not as a factual detail.

    CAMERA AND COMPOSITION:
    - Use a stable, directly overhead view, but orient and frame it to fit the described road geometry rather than forcing a vertical straight road.
    - Keep both complete vehicles visible with clear space around them. Keep their approach, maneuver, and contact inside the frame; do not crop vehicles at the edges or make them appear/disappear abruptly.
    - Keep the road markings clear and avoid unrelated traffic, signs, or visual effects.

    MOVEMENT AND CONTACT:
    - Show continuous, physically plausible paths that follow the stated starting positions and maneuvers.
    - Preserve the contact area specified for each vehicle and map the two areas to the correct vehicles. Do not invent an exact impact angle, speed, damage, or secondary collision unless the JSON provides it.
    - Present the scene in this order: establish the road and vehicles, show their approach and stated maneuvers, depict the first contact clearly, then show only a brief natural settling.
    - Do not include timestamps, timecodes, duration values, or frame counts.

    OUTPUT:
    - Return only one concise English paragraph. Do not include a JSON dump, headings, bullet points, or unsupported facts.
    """

    user_content = f"Generate a trajectory-focused visual reconstruction prompt strictly adhering to this accident JSON:\n{json.dumps(kaza_json, ensure_ascii=False, indent=2)}"

    for model_adi in YEDEK_MODELLER:
        try:
            response = client.models.generate_content(
                model=model_adi,
                contents=user_content,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction
                )
            )
            prompt = (response.text or "").strip()
            if not prompt:
                print(f"{model_adi} boş prompt döndürdü. Sonraki modele geçiliyor...")
                continue
            if _VIDEO_TIMING_PATTERN.search(prompt):
                print(f"{model_adi} zaman bilgisi içeren prompt döndürdü. Sonraki modele geçiliyor...")
                continue
            print(f"Başarılı model: {model_adi}")
            return prompt
        except Exception as e:
            print(f"{model_adi} yanıt vermedi ({e}). Sonraki modele geçiliyor...")
            time.sleep(2)

    print("Tüm Google modelleri şu an meşgul.")
    return None


# ============================================================================
# YENİ AKIŞ: Tutanak -> yapılandırılmış sahne (Gemini) -> kodla video (sahne.py)
# ============================================================================
import unicodedata

from pydantic import ValidationError

from sahne import Sahne

# Kroki okumak zor bir görsel muhakeme işi: "lite" modellere sessizce düşme.
SAHNE_MODELLERI = [m for m in YEDEK_MODELLER if "lite" not in m] or YEDEK_MODELLER

SAHNE_TALIMATI = """
Sen Türkiye "Maddi Hasarlı Trafik Kazası Tespit Tutanağı" krokilerini okuyan bir adli kaza analistisin.
Görevin krokiyi, kağıtta çizildiği haliyle yapılandırılmış bir sahneye çevirmek. Videoyu ve araç
hareketlerini program çizecek; sen yalnızca şemadaki alanları seçeceksin.

Girdiler: tutanağın tamamı, varsa 7., 8., 9. ve 10. bölümlerin büyütülmüş kırpıntıları ve ham OCR metni.
Kroki için 9. bölüm kırpıntısını, temas bölgesi için 7. bölüm kırpıntısını esas al. Ham OCR el yazısında
çok hatalıdır; yalnızca ipucu olarak kullan.

1) kroki_gozlemi: Karar vermeden önce yalnızca gördüğünü yaz (en fazla 6 kısa cümle): her yol krokide
   yatay mı dikey mi çizilmiş ve adı ne; her şeritteki okların yönü; dikey yol kavşağın üstünde ve
   altında devam ediyor mu; yatay yol solda ve sağda devam ediyor mu; A ve B kutuları hangi yol kolunda
   duruyor ve kutuların içindeki ok hangi yönü gösteriyor; varsa dönüş okları.

2) YÖNLER: Her zaman kağıttaki ekran yönünü kullan: sola, saga, yukari, asagi. Pusula yönü kullanma,
   krokiyi zihninde döndürme.

3) YOLLAR: Krokide bir yatay ve bir dikey yol varsa ikisini de yaz; kavşak yoksa yalnızca tek yolu yaz.
   Bir yoldaki tüm oklar aynı yönü gösteriyorsa tek_yon=true ve akis_yonu o yön. Zıt yönlü oklar varsa
   tek_yon=false ve akis_yonu=null. serit_sayisi o yolda çizilen toplam şerit sayısıdır (çift yönlü
   yolda çift sayı). Sağdan trafik: çift yönlü yatay yolda üst şerit(ler) sola, alt şerit(ler) sağa;
   çift yönlü dikey yolda sol şerit(ler) aşağı, sağ şerit(ler) yukarı akar.

4) kavsak_kollari: Kavşaktan çıkan ve krokide çizilmiş kollar (ust, alt, sol, sag). Dört yol kavşakta
   dördü, T kavşakta üçü. Tek yol varsa o yolun iki ucu.

5) ARAÇLAR:
   - yol: Aracın kutusunun kazadan hemen önce bulunduğu yol, yani kavşağa girdiği kolun ait olduğu yol.
     Bir aracın dönüş yaptığı yol, bulunduğu yol değildir.
   - yon: Kutunun içindeki okun gösterdiği yön (dönüşten önceki hareket yönü).
   - serit: O yöndeki şeritler arasında ekranda üstten (yatay yol) ya da soldan (dikey yol) 0'dan
     başlayan sıra.
   - manevra: duz, saga_don, sola_don (sürücünün kendi sağı/solu), serit_degistir_sola,
     serit_degistir_saga, duruyor. Sürücü ifadeleri ve 8. bölümde X işaretli kutucuklar
     (ör. "Sağa dönüş kurallarına uymamak") manevrayı doğrulamak için kullanılır.
   - hatali_serite_giris: İfadede "ters şerit", "karşı şerit", "geniş açıyla döndüm" gibi bir anlatım
     varsa veya krokide araç karşı yön şeridine girmiş çizilmişse true.
   - tutanak_temas: 7. bölümde her aracın kendi şekli üzerindeki ok. Şekil önü yukarı bakacak biçimde
     kuşbakışı çizilmiştir: ok şeklin üst ucunda ve sol yarısındaysa on_sol, ortadaysa on_orta, sağ
     yarısındaysa on_sag; yan kenardaysa sol_yan/sag_yan; alt uçtaysa arka_sol/arka_orta/arka_sag.

6) Plaka, isim, telefon, adres gibi kişisel verileri hiçbir alana yazma. renk_hex alanını null bırak.
7) olay_ozeti: Kişisel veri içermeyen tek cümle.
"""

_BOLUM_CAPALARI = {
    "kusurlar": ("uygun kutulara", "isareti koyunuz"),
    "hasar": ("ilk darbe",),
    "kroki": ("carpisma yerinin", "taslagini ciziniz"),
    "ifadeler": ("surucu gor",),
    "imza": ("imzalari",),
}
_KIRPINTI_SIRASI = (
    ("kusurlar", "hasar", "8. bölüm — kusur/ihlal kutucukları"),
    ("hasar", "kroki", "7. bölüm — aracın ilk darbe aldığı yer"),
    ("kroki", "ifadeler", "9. bölüm — kaza krokisi"),
    ("ifadeler", "imza", "10. bölüm — sürücü görüşleri"),
)


def _sade(metin):
    metin = metin.casefold().translate(str.maketrans({"ı": "i"}))
    metin = unicodedata.normalize("NFKD", metin)
    return "".join(c for c in metin if not unicodedata.combining(c))


def _bolum_basliklari(satirlar):
    """OCR satırlarından tutanak bölüm başlıklarının üst y koordinatlarını bulur."""
    ust_y = {}
    for satir in satirlar or []:
        kutu = satir.get("box")
        if not kutu:
            continue
        metin = _sade(satir.get("text", ""))
        for bolum, capalar in _BOLUM_CAPALARI.items():
            if any(capa in metin for capa in capalar):
                ust_y[bolum] = min(ust_y.get(bolum, kutu[1]), kutu[1])
    return ust_y


def tutanak_bolgelerini_kirp(gorsel_yolu, satirlar):
    """Kroki, darbe yeri, kusur kutucukları ve ifadeleri ayrı ve büyütülmüş görsellere ayırır.
    Başlıklar OCR'da bulunamazsa o bölüm atlanır; tam sayfa zaten ayrıca gönderilir."""
    with Image.open(gorsel_yolu) as resim:
        resim = resim.convert("RGB")
    genislik, yukseklik = resim.size
    ust_y = _bolum_basliklari(satirlar)
    kirpintilar = []
    for bas, son, etiket in _KIRPINTI_SIRASI:
        if bas not in ust_y:
            continue
        y1 = max(0, ust_y[bas] - 8)
        y2 = ust_y.get(son)
        if y2 is None or y2 <= y1 + 40:
            y2 = min(yukseklik, y1 + int(0.2 * yukseklik))
        parca = resim.crop((0, y1, genislik, y2))
        olcek = min(2.5, max(1.0, 1800 / parca.width))
        if olcek > 1:
            parca = parca.resize((int(parca.width * olcek), int(parca.height * olcek)), Image.LANCZOS)
        kirpintilar.append((etiket, parca))
    return kirpintilar


def _sahne_metinlerini_maskele(sahne: Sahne) -> Sahne:
    veri = sahne.model_dump()
    veri["kroki_gozlemi"] = hassas_metni_maskele(veri.get("kroki_gozlemi") or "", preserve_narrative=True)
    veri["olay_ozeti"] = hassas_metni_maskele(veri.get("olay_ozeti") or "", preserve_narrative=True)
    for arac in veri["araclar"]:
        arac["marka_model"] = hassas_metni_maskele(arac["marka_model"])
        arac["renk_hex"] = None  # renkler kodla atanır
    return Sahne.model_validate(veri)


def _dogrulama_mesaji(hata: ValidationError):
    ilk = hata.errors()[0]
    return f"{'.'.join(str(p) for p in ilk.get('loc', ()))}: {ilk.get('msg', '')}".strip(": ")


def tutanagi_sahneye_cevir(ocr_ham_metin, gorsel_yolu, satirlar=None, api_key=None):
    """Tutanaktan `Sahne` çıkarır. Dönüş: (Sahne, model_adi) veya (None, None)."""
    client = genai.Client(api_key=api_key) if api_key else genai.Client()
    icerik = ["Tutanağın tamamı (kişisel alanlar karartılmış):", Image.open(gorsel_yolu)]
    for etiket, parca in tutanak_bolgelerini_kirp(gorsel_yolu, satirlar):
        icerik += [f"Büyütülmüş kırpıntı — {etiket}:", parca]
    icerik.append("Ham OCR metni (el yazısında hatalıdır, yalnızca ipucu):\n" + (ocr_ham_metin or ""))
    config = types.GenerateContentConfig(
        system_instruction=SAHNE_TALIMATI,
        response_mime_type="application/json",
        response_schema=Sahne,
        temperature=0,
    )

    for model_adi in SAHNE_MODELLERI:
        duzeltme = None
        for _ in range(2):  # doğrulama hatasında aynı modele bir kez düzeltme şansı ver
            ek = [f"Önceki cevabın şu doğrulama hatasını verdi, düzeltip tüm JSON'u tekrar ver: {duzeltme}"] if duzeltme else []
            try:
                response = client.models.generate_content(model=model_adi, contents=icerik + ek, config=config)
                sahne = _sahne_metinlerini_maskele(Sahne.model_validate_json(response.text or ""))
                print(f"✅ Sahne çıkarıldı (Model: {model_adi})")
                return sahne, model_adi
            except ValidationError as hata:
                duzeltme = _dogrulama_mesaji(hata)
                print(f"⚠️ {model_adi} tutarsız sahne döndürdü ({duzeltme}).")
            except Exception as hata:
                print(f"⚠️ {model_adi} başarısız oldu ({hata}). Sonraki modele geçiliyor...")
                time.sleep(2)
                break

    print("❌ Tutanaktan sahne çıkarılamadı.")
    return None, None
