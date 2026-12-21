import re
import unicodedata


KIMLIK_DESENI = re.compile(r"(?<!\d)[1-9]\d{10}(?!\d)")
TELEFON_DESENI = re.compile(
    r"(?<!\d)(?:\+?90[\s().-]*)?(?:0[\s().-]*)?5\d{2}[\s().-]*\d{3}[\s.-]*\d{2}[\s.-]*\d{2}(?!\d)"
)
EPOSTA_DESENI = re.compile(r"(?<!\w)[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}(?!\w)")
PLAKA_DESENI = re.compile(
    r"(?<!\d)(?:0[1-9]|[1-7]\d|8[01])\s?[A-Z]{1,3}\s?\d{2,4}(?!\d)",
    re.IGNORECASE,
)
KISISEL_ALAN_DESENI = re.compile(
    r"\b(?:ad[ıi]\s*soyad[ıi]|kimlik\s*no|t\.?\s*c\.?\s*kimlik|telefon|adres|plaka|sürücü\s*bilgileri|araç\s*sahibi)\b",
    re.IGNORECASE,
)
KISISEL_SATIR_BASI_DESENI = re.compile(
    r"^\s*(?:\d+[.)]\s*)?(?:ad[ıi]\s*soyad[ıi]|kimlik\s*no|t\.?\s*c\.?\s*kimlik|telefon(?:\s*(?:no|numarası))?|adres|plaka|araç\s*sahibi)\s*(?:[:=-]\s*)?\S.*$",
    re.IGNORECASE,
)

SECTION_ALIASES = (
    ("Görgü Tanıkları", ("görgü tanıkları", "görgü tanığı")),
    ("Sürücü Bilgileri", ("sürücü bilgileri",)),
    ("Araç Bilgileri", ("araç bilgileri",)),
    ("Trafik Sigortası", ("trafik sigortası", "sigorta bilgileri")),
    ("Yeşil Kart", ("yeşil kart", "yeşilkart", "green card")),
)
SECTION_NUMBERS = {
    "Görgü Tanıkları": "3",
    "Sürücü Bilgileri": "4",
    "Araç Bilgileri": "5",
    "Trafik Sigortası": "6",
    "Yeşil Kart": "8",
}
FORM_COLUMNS = {
    "A": (0.04, 0.34),
    "B": (0.66, 0.945),
}
GREEN_CARD_COLUMNS = {
    "A": (0.34, 0.50),
    "B": (0.50, 0.66),
}
VEHICLE_ROW_LABELS = {
    "chassis": ("şasi no", "şase no", "şasi numarası", "şase numarası"),
    "model": ("marka ve modeli", "marka ve model", "marka model"),
    "plate": ("plaka", "plakası"),
}
INSURANCE_PERIOD_LABELS = (
    "poliçenin başlangıç bitiş tarihi",
    "poliçenin başlangıç ve bitiş tarihi",
    "poliçe başlangıç bitiş tarihi",
    "poliçe başlangıç ve bitiş tarihi",
    "policenin baslangic bitis tarihi",
)
INSURANCE_ROW_LABELS = (
    "sigortalının adı soyadı",
    "t c kimlik vergi no",
    "acente no",
    "poliçe no",
    "tramer belge no",
    "tramer",
)
GREEN_CARD_ROW_LABELS = (
    "yeşilkart no",
    "yeşil kart no",
    "ülke",
    "pasaport no",
)
SECTION_MIN_OCR_SCORE = 0.20
NARRATIVE_START_LABELS = (
    "aracın ilk aldığı darbe",
    "aracın ilk aldığı darbe aldığı yeri",
)

FIELD_RULES = (
    ("Görgü Tanıkları", "Tanık adı-soyadı", ("adı soyadı", "ad soyadı", "tanık adı"), True),
    ("Görgü Tanıkları", "Tanık adresi", ("tanık adresi", "adresi", "adres", "ikametgah"), True),
    ("Görgü Tanıkları", "Tanık telefonu", ("telefon numarası", "telefon no", "telefon", "tel no", "gsm"), True),
    ("Sürücü Bilgileri", "Sürücü adı-soyadı", ("adı soyadı", "ad soyadı", "sürücü adı"), True),
    ("Sürücü Bilgileri", "T.C. kimlik numarası", ("t.c. kimlik numarası", "t.c. kimlik no", "t.c. kimlik", "t.c.kimlik", "tc kimlik numarası", "tc kimlik no", "t c kimlik no", "kimlik numarası", "kimlik no", "tckn"), False),
    ("Sürücü Bilgileri", "Ehliyet/kimlik numarası", ("sürücü belgesi no ve sınıfı", "sürücü belge no ve sınıfı", "sürücü belgesi seri numarası", "sürücü belgesi seri no", "sürücü belgesi numarası", "sürücü belge no", "sürücü belgesi no", "ehliyet numarası", "ehliyet no", "belge seri no", "belge numarası"), False),
    ("Sürücü Bilgileri", "Doğum yeri/tarihi", ("doğum yeri ve tarihi", "doğum yeri", "doğum tarihi"), False),
    ("Sürücü Bilgileri", "Sürücü adresi", ("ikametgah adresi", "sürücü adresi", "adresi", "adres"), True),
    ("Sürücü Bilgileri", "Sürücü telefonu", ("telefon numarası", "telefon no", "telefon", "tel no", "gsm"), True),
    ("Araç Bilgileri", "Plaka", ("araç plakası", "plakası", "plaka"), False),
    ("Araç Bilgileri", "Şasi numarası", ("şasi numarası", "şasi no", "şase numarası", "şase no", "şasi", "şase"), False),
    ("Araç Bilgileri", "Motor numarası", ("motor numarası", "motor no"), False),
    ("Araç Bilgileri", "Ruhsat numarası", ("ruhsat seri numarası", "ruhsat seri no", "ruhsat numarası", "ruhsat no", "tescil belgesi no", "tescil no"), False),
    ("Trafik Sigortası", "Poliçe numarası", ("poliçe numarası", "poliçe no", "poliçe"), False),
    ("Trafik Sigortası", "Sigortalı adı-soyadı", ("sigortalının adı soyadı", "sigortalı adı soyadı"), True),
    ("Trafik Sigortası", "Sigortalı adresi", ("sigortalının adresi", "sigortalı adresi"), True),
    ("Trafik Sigortası", "Sigortalı kimlik/vergi numarası", ("t.c. kimlik/vergi no", "t.c. kimlik / vergi no", "tc kimlik vergi no", "kimlik/vergi no", "vergi no"), False),
    ("Trafik Sigortası", "Acente bilgisi", ("acente numarası", "acente no", "acente adı", "acente"), False),
    ("Trafik Sigortası", "TRAMER numarası", ("tramer numarası", "tramer no", "tramer"), False),
    ("Trafik Sigortası", "Tutanak/polis numarası", ("tutanak numarası", "tutanak no", "polis numarası", "polis no"), False),
    ("Yeşil Kart", "Yeşil kart/pasaport numarası", ("yeşil kart numarası", "yeşil kart no", "yeşilkart numarası", "yeşilkart no", "green card no", "pasaport numarası", "pasaport no", "passport no"), False),
)

DIRECT_PATTERNS = (
    (KIMLIK_DESENI, "Kimlik numarası"),
    (TELEFON_DESENI, "Telefon"),
    (EPOSTA_DESENI, "E-posta"),
    (PLAKA_DESENI, "Plaka"),
)


def mask_sensitive_text(text, preserve_narrative=False):
    cleaned_lines = []
    for line in text.splitlines():
        if (
            KISISEL_ALAN_DESENI.search(line)
            and (
                not preserve_narrative
                or KISISEL_SATIR_BASI_DESENI.search(line)
            )
        ):
            cleaned_lines.append("[KİŞİSEL BİLGİ SATIRI MASKELENDİ]")
            continue
        cleaned_line = line
        for pattern, _ in DIRECT_PATTERNS:
            cleaned_line = pattern.sub("[MASKELENDİ]", cleaned_line)
        cleaned_lines.append(cleaned_line)
    return "\n".join(cleaned_lines)


def _normalize(text):
    text = text.casefold().translate(str.maketrans({"ı": "i"}))
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _alias_match(text, alias):
    normalized_text = _normalize(text)
    normalized_alias = _normalize(alias)
    if not normalized_alias:
        return None
    pattern = r"(?<![a-z0-9])" + re.escape(normalized_alias) + r"(?![a-z0-9])"
    return re.search(pattern, normalized_text)


def _field_matches(text, section):
    matches = []
    for field_section, field_name, aliases, requires_section in FIELD_RULES:
        if section == field_section or (section is None and not requires_section):
            matching_aliases = [
                (alias, _alias_match(text, alias))
                for alias in aliases
            ]
            matching_aliases = [(alias, match) for alias, match in matching_aliases if match]
            if matching_aliases:
                alias, match = max(matching_aliases, key=lambda item: len(_normalize(item[0])))
                matches.append({
                    "section": field_section,
                    "field": field_name,
                    "alias_start": match.start(),
                    "alias_end": match.end(),
                    "normalized_length": len(_normalize(text)),
                    "alias": alias,
                })
    most_specific = []
    for match in sorted(
        matches,
        key=lambda item: item["alias_end"] - item["alias_start"],
        reverse=True,
    ):
        overlaps_existing = any(
            match["alias_start"] < existing["alias_end"]
            and existing["alias_start"] < match["alias_end"]
            for existing in most_specific
        )
        if not overlaps_existing:
            most_specific.append(match)
    return sorted(most_specific, key=lambda item: item["alias_start"])


def _contains_field_label(text):
    return any(_alias_match(text, alias) for _, _, aliases, _ in FIELD_RULES for alias in aliases)


def _is_section_heading(text, section):
    normalized = _normalize(text)
    if not any(_normalize(alias) in normalized for alias in dict(SECTION_ALIASES)[section]):
        return False
    if re.search(rf"(?<!\d){SECTION_NUMBERS[section]}(?!\d)", normalized):
        return True
    if section == "Görgü Tanıkları":
        return "gorgu taniklari" in normalized
    if section == "Sürücü Bilgileri":
        return "surucu bilgileri" in normalized
    if section == "Araç Bilgileri":
        return "arac bilgileri" in normalized
    if section == "Trafik Sigortası":
        return "trafik sigortasi" in normalized and (
            "bilgileri" in normalized or normalized == "trafik sigortasi"
        )
    if section == "Yeşil Kart":
        return "arac yesilkart" in normalized or any(
            marker in normalized
            for marker in ("bilgileri", "belgesine", "bolum", "doldurulacak")
        )
    return False


def _find_section_header_lines(lines):
    headers = []
    for line in lines:
        box = line.get("box")
        if not box or not _has_reliable_section_score(line):
            continue
        text = line.get("text", "")
        for section, _ in SECTION_ALIASES:
            if _is_section_heading(text, section):
                headers.append({"section": section, "box": box})
                break
    return sorted(headers, key=lambda header: header["box"][1])


def _find_section_headings(lines):
    return [
        (header["box"][1], header["section"])
        for header in _find_section_header_lines(lines)
    ]


def _section_at_y(y, headings):
    active_section = None
    for heading_y, section in headings:
        if heading_y > y:
            break
        active_section = section
    return active_section


def _section_for_line(line, headings, section_anchors, height):
    box = line["box"]
    center_y = (box[1] + box[3]) / 2
    active_section = _section_at_y(center_y, headings)
    nearby_heading = min(
        headings,
        key=lambda heading: abs(heading[0] - center_y),
        default=None,
    )
    if nearby_heading and abs(nearby_heading[0] - center_y) <= height * 0.05:
        return nearby_heading[1]
    nearby_anchor = min(
        section_anchors,
        key=lambda anchor: abs(anchor[0] - center_y),
        default=None,
    )
    if nearby_anchor and abs(nearby_anchor[0] - center_y) <= height * 0.05:
        if active_section is None or nearby_anchor[1] != active_section:
            return nearby_anchor[1]
    return active_section


def _is_label_or_heading(text):
    return _contains_field_label(text) or any(
        _normalize(alias) in _normalize(text)
        for _, aliases in SECTION_ALIASES
        for alias in aliases
    )


def _expanded_box(box, width, height, margin_x=None, margin_y=None):
    margin_x = max(2, round(width * 0.003)) if margin_x is None else margin_x
    margin_y = max(2, round(height * 0.003)) if margin_y is None else margin_y
    x1, y1, x2, y2 = box
    result = [
        max(0, int(x1 - margin_x)),
        max(0, int(y1 - margin_y)),
        min(width, int(x2 + margin_x)),
        min(height, int(y2 + margin_y)),
    ]
    return result if result[2] > result[0] and result[3] > result[1] else None


def _matched_text_box(text, box, start, end, width, height):
    text_length = max(1, len(text))
    line_width = box[2] - box[0]
    match_box = [
        box[0] + line_width * start / text_length,
        box[1],
        box[0] + line_width * end / text_length,
        box[3],
    ]
    return _expanded_box(match_box, width, height)


def _normalized_cell_bounds(section, field, box, width):
    center_x = (box[0] + box[2]) / (2 * width)
    if section == "Görgü Tanıkları":
        if field == "Tanık adı-soyadı":
            return 0.04, 0.16
        if field == "Tanık adresi":
            return 0.15, 0.84
        if field == "Tanık telefonu":
            return 0.84, 0.99
        return None
    if section == "Yeşil Kart":
        return (0.34, 0.52) if center_x < 0.52 else (0.52, 0.69)
    if section in ("Sürücü Bilgileri", "Araç Bilgileri", "Trafik Sigortası"):
        if center_x <= 0.35:
            return 0.04, 0.34
        if center_x >= 0.65:
            return 0.68, 0.99
    return None


def _clip_to_cell(box, cell_bounds, width):
    safety_gap = max(5, round(width * 0.004))
    left = max(0, round(cell_bounds[0] * width) + safety_gap)
    right = min(width, round(cell_bounds[1] * width) - safety_gap)
    clipped = [max(box[0], left), box[1], min(box[2], right), box[3]]
    return clipped if clipped[2] - clipped[0] >= max(4, round(width * 0.01)) else None


def _candidate_from_label(lines, label_index, match, width, height):
    label_line = lines[label_index]
    label_box = label_line.get("box")
    if not label_box:
        return None

    x1, y1, x2, y2 = label_box
    label_height = max(1, y2 - y1)
    normalized_length = max(1, match["normalized_length"])
    label_end_x = x1 + (x2 - x1) * match["alias_end"] / normalized_length
    section = match["section"]
    cell_bounds = _normalized_cell_bounds(section, match["field"], label_box, width)
    if not cell_bounds:
        return None
    cell_left = round(cell_bounds[0] * width)
    cell_right = round(cell_bounds[1] * width)
    field_lines = []

    normalized_label = _normalize(label_line.get("text", ""))
    same_line_suffix = normalized_label[match["alias_end"]:].strip()
    if (
        same_line_suffix
        and any(char.isalnum() for char in same_line_suffix)
        and not _contains_field_label(same_line_suffix)
    ):
        value_start = label_end_x + max(5, round(width * 0.005))
        value_box = _expanded_box(
            [value_start, y1, x2, y2],
            width,
            height,
            margin_x=0,
        )
        if value_box:
            value_box = _clip_to_cell(value_box, cell_bounds, width)
        if value_box:
            field_lines.append((value_box, "ocr_label_value", 0.91))

    if not field_lines:
        for index, line in enumerate(lines):
            if index == label_index or not line.get("box") or _is_label_or_heading(line.get("text", "")):
                continue
            value_box = line["box"]
            value_x1, value_y1, value_x2, value_y2 = value_box
            value_center_y = (value_y1 + value_y2) / 2
            label_center_y = (y1 + y2) / 2
            vertical_gap = abs(value_center_y - label_center_y)
            row_tolerance = max(label_height * 1.25, height * 0.009)
            horizontal_gap = value_x1 - label_end_x
            if (
                vertical_gap <= row_tolerance
                and horizontal_gap >= -width * 0.008
                and horizontal_gap <= cell_right - label_end_x
            ):
                value_box = _clip_to_cell(value_box, cell_bounds, width)
                if value_box:
                    field_lines.append((value_box, "ocr_label_value", 0.86))

        if not field_lines:
            for index, line in enumerate(lines):
                if index == label_index or not line.get("box") or _is_label_or_heading(line.get("text", "")):
                    continue
                value_box = line["box"]
                value_x1, value_y1, value_x2, value_y2 = value_box
                below_gap = value_y1 - y2
                if (
                    0 <= below_gap <= max(label_height * 3, height * 0.025)
                    and value_x1 >= x1 - width * 0.01
                    and value_x1 <= x2 + width * 0.12
                ):
                    value_box = _clip_to_cell(value_box, cell_bounds, width)
                    if value_box:
                        field_lines.append((value_box, "ocr_label_value", 0.78))

    if field_lines:
        value_box, source, base_confidence = min(
            field_lines,
            key=lambda item: (
                abs(((item[0][1] + item[0][3]) / 2) - ((y1 + y2) / 2))
                + max(0, item[0][0] - x2) * 0.2
            ),
        )
        box = _expanded_box(value_box, width, height)
    else:
        next_label_x = min(
            (
                line["box"][0]
                for index, line in enumerate(lines)
                if index != label_index
                and line.get("box")
                and abs(((line["box"][1] + line["box"][3]) / 2) - ((y1 + y2) / 2)) <= max(label_height, height * 0.009)
                and line["box"][0] > x2
                and cell_left <= line["box"][0] <= cell_right
                and _is_label_or_heading(line.get("text", ""))
            ),
            default=min(width, label_end_x + width * 0.18),
        )
        cell_gap = max(8, round(width * 0.008))
        value_x1 = min(width, max(x2, label_end_x) + cell_gap)
        value_x1 = max(value_x1, cell_left + cell_gap)
        value_x2 = min(width, next_label_x - cell_gap, cell_right - cell_gap)
        if value_x2 - value_x1 < max(4, round(width * 0.015)):
            return None
        box = _expanded_box([value_x1, y1, value_x2, y2], width, height)
        if box:
            box = _clip_to_cell(box, cell_bounds, width)
        source = "form_layout_estimate"
        base_confidence = 0.48

    if not box:
        return None

    line_score = min(
        1.0,
        max(0.0, float(label_line.get("score", 1.0))),
    )
    return {
        "box": box,
        "category": match["field"],
        "field": match["field"],
        "section": section,
        "source": source,
        "confidence": round(base_confidence * line_score, 2),
    }


def _intersection_over_union(first, second):
    x1 = max(first[0], second[0])
    y1 = max(first[1], second[1])
    x2 = min(first[2], second[2])
    y2 = min(first[3], second[3])
    intersection = max(0, x2 - x1) * max(0, y2 - y1)
    if not intersection:
        return 0
    first_area = (first[2] - first[0]) * (first[3] - first[1])
    second_area = (second[2] - second[0]) * (second[3] - second[1])
    return intersection / (first_area + second_area - intersection)


def _box_coverage(inner, outer):
    x1 = max(inner[0], outer[0])
    y1 = max(inner[1], outer[1])
    x2 = min(inner[2], outer[2])
    y2 = min(inner[3], outer[3])
    intersection = max(0, x2 - x1) * max(0, y2 - y1)
    inner_area = (inner[2] - inner[0]) * (inner[3] - inner[1])
    return intersection / inner_area if inner_area else 0


def _line_matches_label(line, aliases):
    normalized = _normalize(line.get("text", ""))
    return any(_normalize(alias) in normalized for alias in aliases)


def _has_reliable_section_score(line):
    score = line.get("score")
    if score is None:
        return True
    try:
        return float(score) >= SECTION_MIN_OCR_SCORE
    except (TypeError, ValueError):
        return False


def _form_column_for_box(box, width, columns=FORM_COLUMNS):
    center_x = (box[0] + box[2]) / (2 * width)
    for column, (left, right) in columns.items():
        if left <= center_x <= right:
            return column
    return None


def _section_header_for_column(headers, section, column, width):
    matches = [header for header in headers if header["section"] == section]
    same_column = [
        header for header in matches
        if _form_column_for_box(header["box"], width) == column
    ]
    if same_column:
        return min(same_column, key=lambda header: header["box"][1])
    return matches[0] if len(matches) == 1 else None


def _section_label_lines(lines, section, columns, width, top, bottom):
    matched = []
    for line in lines:
        box = line.get("box")
        if not box or not _field_matches(line.get("text", ""), section):
            continue
        center_y = (box[1] + box[3]) / 2
        if (
            top <= center_y < bottom
            and _form_column_for_box(box, width, columns) is not None
        ):
            matched.append(line)
    return matched


def _distinct_row_centers(lines, height):
    centers = sorted(
        (line["box"][1] + line["box"][3]) / 2
        for line in lines
    )
    distinct = []
    for center in centers:
        if not distinct or center - distinct[-1] > height * 0.008:
            distinct.append(center)
    return distinct


def _infer_driver_section_top(lines, column, vehicle_header, width, height):
    bottom = vehicle_header["box"][1]
    search_top = max(0, bottom - height * 0.32)
    labels = _section_label_lines(
        lines, "Sürücü Bilgileri", FORM_COLUMNS, width, search_top, bottom
    )
    labels = [
        line for line in labels
        if _form_column_for_box(line["box"], width) == column
    ]
    row_centers = _distinct_row_centers(labels, height)
    if len(row_centers) < 3:
        return None

    specific_fields = {
        "T.C. kimlik numarası",
        "Ehliyet/kimlik numarası",
        "Doğum yeri/tarihi",
    }
    if not any(
        match["field"] in specific_fields
        for line in labels
        for match in _field_matches(line.get("text", ""), "Sürücü Bilgileri")
    ):
        return None

    row_step = row_centers[1] - row_centers[0]
    if not height * 0.005 <= row_step <= height * 0.06:
        return None
    return max(0, round(row_centers[0] - row_step * 1.2))


def _infer_witness_section_top(lines, driver_top, width, height):
    labels = _section_label_lines(
        lines, "Görgü Tanıkları", {"A": (0.04, 0.945)}, width, 0, driver_top
    )
    field_names = {
        match["field"]
        for line in labels
        for match in _field_matches(line.get("text", ""), "Görgü Tanıkları")
    }
    if len(field_names) < 2:
        return None
    first_label_top = min(line["box"][1] for line in labels)
    return max(0, round(first_label_top - height * 0.04))


def _section_region(bounds, top, bottom, width, height):
    if bottom <= top:
        return None
    left, right = bounds
    box = [
        max(0, round(left * width) + 5),
        max(0, round(top) + 4),
        min(width, round(right * width) - 5),
        min(height, round(bottom) - 5),
    ]
    return box if box[2] > box[0] and box[3] > box[1] else None


def _section_candidate(section, field, boxes):
    valid_boxes = [box for box in boxes if box]
    if not valid_boxes:
        return None
    return {
        "box": valid_boxes[0],
        "boxes": valid_boxes,
        "category": "Bölüm maskeleme",
        "field": field,
        "section": section,
        "source": "form_section",
        "confidence": 0.95,
    }


def _section_row_lines(lines, aliases, width, columns, top, bottom):
    matched = []
    for line in lines:
        box = line.get("box")
        if (
            not box
            or not _has_reliable_section_score(line)
            or not _line_matches_label(line, aliases)
        ):
            continue
        center_y = (box[1] + box[3]) / 2
        if top <= center_y <= bottom and _form_column_for_box(box, width, columns):
            matched.append(line)
    return matched


def _vehicle_model_row_bounds(lines, column, width, top, bottom, height):
    model_lines = _section_row_lines(
        lines, VEHICLE_ROW_LABELS["model"], width, FORM_COLUMNS, top, bottom
    )
    if not model_lines:
        return None

    column_models = [
        line for line in model_lines
        if _form_column_for_box(line["box"], width) == column
    ]
    model_line = min(column_models or model_lines, key=lambda line: line["box"][1])
    model_y = (model_line["box"][1] + model_line["box"][3]) / 2

    chassis_lines = _section_row_lines(
        lines, VEHICLE_ROW_LABELS["chassis"], width, FORM_COLUMNS, top, bottom
    )
    plate_lines = _section_row_lines(
        lines, VEHICLE_ROW_LABELS["plate"], width, FORM_COLUMNS, top, bottom
    )
    column_chassis = [
        line for line in chassis_lines
        if _form_column_for_box(line["box"], width) == column
    ]
    column_plates = [
        line for line in plate_lines
        if _form_column_for_box(line["box"], width) == column
    ]
    chassis_lines = column_chassis or chassis_lines
    plate_lines = column_plates or plate_lines

    previous_rows = [
        (line["box"][1] + line["box"][3]) / 2
        for line in chassis_lines
        if (line["box"][1] + line["box"][3]) / 2 < model_y
    ]
    next_rows = [
        (line["box"][1] + line["box"][3]) / 2
        for line in plate_lines
        if (line["box"][1] + line["box"][3]) / 2 > model_y
    ]
    if not previous_rows or not next_rows:
        return None

    previous_y = max(previous_rows)
    next_y = min(next_rows)
    if model_y - previous_y > height * 0.06 or next_y - model_y > height * 0.06:
        return None
    return (previous_y + model_y) / 2, (model_y + next_y) / 2


def _insurance_end_y(lines, column, width, top, height):
    period_lines = _section_row_lines(
        lines, INSURANCE_PERIOD_LABELS, width, FORM_COLUMNS, top, height
    )
    column_periods = [
        line for line in period_lines
        if _form_column_for_box(line["box"], width) == column
    ]
    period_lines = column_periods or period_lines
    if not period_lines:
        return None
    period_line = max(period_lines, key=lambda line: line["box"][3])
    period_y = (period_line["box"][1] + period_line["box"][3]) / 2

    row_lines = _section_row_lines(
        lines, INSURANCE_ROW_LABELS, width, FORM_COLUMNS, top, period_y
    )
    column_rows = [
        line for line in row_lines
        if _form_column_for_box(line["box"], width) == column
    ]
    row_lines = column_rows or row_lines
    previous_rows = [
        (line["box"][1] + line["box"][3]) / 2
        for line in row_lines
        if (line["box"][1] + line["box"][3]) / 2 < period_y
    ]
    if previous_rows:
        padding = (period_y - max(previous_rows)) / 2
    else:
        padding = height * 0.01
    padding = min(max(padding, height * 0.008), height * 0.02)
    return min(height, round(period_y + padding))


def _narrative_start_y(lines, width, after_y):
    anchors = _section_row_lines(
        lines, NARRATIVE_START_LABELS, width, FORM_COLUMNS, after_y, float("inf")
    )
    return min((line["box"][1] for line in anchors), default=None)


def _green_card_end_y(lines, width, top, height):
    passport_lines = _section_row_lines(
        lines, ("pasaport no", "passport no"), width, GREEN_CARD_COLUMNS, top, height
    )
    if not passport_lines:
        return None
    passport_line = max(passport_lines, key=lambda line: line["box"][3])
    passport_y = (passport_line["box"][1] + passport_line["box"][3]) / 2
    previous_lines = _section_row_lines(
        lines, GREEN_CARD_ROW_LABELS, width, GREEN_CARD_COLUMNS, top, passport_y
    )
    previous_rows = [
        (line["box"][1] + line["box"][3]) / 2
        for line in previous_lines
        if (line["box"][1] + line["box"][3]) / 2 < passport_y
    ]
    padding = (passport_y - max(previous_rows)) / 2 if previous_rows else height * 0.01
    padding = min(max(padding, height * 0.008), height * 0.02)
    return min(height, round(passport_y + padding))


def _infer_driver_bounds_from_candidates(candidates, width, height):
    driver_candidates = [
        candidate for candidate in candidates
        if candidate["section"] == "Sürücü Bilgileri"
        and candidate["source"] != "regex"
        and candidate["field"] in {
            "Sürücü adı-soyadı",
            "T.C. kimlik numarası",
            "Ehliyet/kimlik numarası",
            "Doğum yeri/tarihi",
            "Sürücü adresi",
            "Sürücü telefonu",
        }
    ]
    plate_candidates = [
        candidate for candidate in candidates
        if candidate["section"] == "Araç Bilgileri"
        and candidate["field"] == "Plaka"
        and candidate["source"] != "regex"
    ]
    if not driver_candidates:
        return None

    driver_columns = {
        _form_column_for_box(candidate["box"], width)
        for candidate in driver_candidates
    }
    driver_field_top = min(candidate["box"][1] for candidate in driver_candidates)
    top_offset = (
        height * 0.03
        if height > width
        else height * (0.06 if len(driver_columns) > 1 else 0.11)
    )
    section_top = max(0, round(driver_field_top - top_offset))
    if not plate_candidates:
        return section_top, None

    plate_field_top = min(candidate["box"][1] for candidate in plate_candidates)
    section_bottom = max(0, round(plate_field_top - height * 0.07))
    if not height * 0.1 <= section_bottom - section_top <= height * 0.4:
        return section_top, None
    return section_top, section_bottom


def _witness_section_bottom(lines, driver_top, width, height):
    control_boundaries = [
        line["box"][1]
        for line in lines
        if line.get("box")
        and line["box"][1] < driver_top
        and any(
            marker in _normalize(line.get("text", ""))
            for marker in ("uygun kutu", "isareti koy")
        )
    ]
    if control_boundaries:
        return min(control_boundaries)

    gap_ratio = 0.03 if height > width else 0.08
    template_boundary = max(0, round(driver_top - height * gap_ratio))
    witness_labels = _section_label_lines(
        lines, "Görgü Tanıkları", {"A": (0.04, 0.945)}, width, 0, driver_top
    )
    if witness_labels:
        label_bottom = max(line["box"][3] for line in witness_labels)
        return min(template_boundary, round(label_bottom + height * 0.07))
    return template_boundary


def _find_section_mask_candidates(lines, width, height, field_candidates):
    headers = _find_section_header_lines(lines)
    candidates = []
    masked_regions = []
    preserved_regions = []
    driver_start_ys = []
    inferred_driver_bounds = _infer_driver_bounds_from_candidates(
        field_candidates, width, height
    )
    driver_headers = [
        header for header in headers if header["section"] == "Sürücü Bilgileri"
    ]
    shared_driver_top = min(
        (header["box"][1] for header in driver_headers),
        default=None,
    )
    vehicle_headers = {
        column: _section_header_for_column(
            headers, "Araç Bilgileri", column, width
        )
        for column in FORM_COLUMNS
    }
    driver_tops = {}
    for column in FORM_COLUMNS:
        vehicle_header = vehicle_headers[column]
        driver_top = shared_driver_top
        if driver_top is None and vehicle_header:
            driver_top = _infer_driver_section_top(
                lines, column, vehicle_header, width, height
            )
        if driver_top is None and inferred_driver_bounds:
            driver_top = inferred_driver_bounds[0]
        driver_tops[column] = driver_top
    inferred_driver_top = min(
        (top for top in driver_tops.values() if top is not None),
        default=None,
    )

    for column, bounds in FORM_COLUMNS.items():
        vehicle_header = vehicle_headers[column]
        insurance_header = _section_header_for_column(
            headers, "Trafik Sigortası", column, width
        )
        driver_top = inferred_driver_top
        if driver_top is not None:
            driver_start_ys.append(driver_top)

        vehicle_bottom = (
            vehicle_header["box"][1]
            if vehicle_header
            else (
                inferred_driver_bounds[1]
                if inferred_driver_bounds and inferred_driver_bounds[1] is not None
                else (
                    max(
                        driver_top,
                        round(insurance_header["box"][1] - height * 0.06),
                    )
                    if inferred_driver_bounds and insurance_header
                    else None
                )
            )
        )
        if (
            driver_top is not None
            and vehicle_bottom is not None
            and vehicle_bottom > driver_top
        ):
            region = _section_region(
                bounds,
                driver_top,
                vehicle_bottom,
                width,
                height,
            )
            candidate = _section_candidate(
                "Sürücü Bilgileri", f"Tüm bölüm — Araç {column}", [region]
            )
            if candidate:
                candidates.append(candidate)
                masked_regions.extend(candidate["boxes"])

        if (
            vehicle_header
            and insurance_header
            and insurance_header["box"][1] > vehicle_header["box"][1]
        ):
            section_top = vehicle_header["box"][1]
            section_bottom = insurance_header["box"][1]
            model_bounds = _vehicle_model_row_bounds(
                lines, column, width, section_top, section_bottom, height
            )
            if model_bounds:
                row_top, row_bottom = model_bounds
                vehicle_boxes = [
                    _section_region(bounds, section_top, row_top, width, height),
                    _section_region(bounds, row_bottom, section_bottom, width, height),
                ]
                candidate = _section_candidate(
                    "Araç Bilgileri",
                    f"Marka-model hariç — Araç {column}",
                    vehicle_boxes,
                )
                preserve_box = _section_region(bounds, row_top, row_bottom, width, height)
                if candidate and preserve_box:
                    candidates.append(candidate)
                    masked_regions.extend(candidate["boxes"])
                    preserved_regions.append(preserve_box)

        if insurance_header:
            insurance_top = insurance_header["box"][1]
            insurance_end = _insurance_end_y(
                lines, column, width, insurance_top, height
            )
            if insurance_end:
                narrative_y = _narrative_start_y(lines, width, insurance_top)
                if narrative_y and narrative_y > insurance_top:
                    insurance_end = min(insurance_end, narrative_y)
                region = _section_region(
                    bounds, insurance_top, insurance_end, width, height
                )
                candidate = _section_candidate(
                    "Trafik Sigortası",
                    f"Tüm bölüm — Araç {column}",
                    [region],
                )
                if candidate:
                    candidates.append(candidate)
                    masked_regions.extend(candidate["boxes"])

    witness = next(
        (header for header in headers if header["section"] == "Görgü Tanıkları"),
        None,
    )
    if driver_start_ys:
        driver_top = min(driver_start_ys)
        witness_bottom = _witness_section_bottom(
            lines, driver_top, width, height
        )
        witness_top = (
            witness["box"][1]
            if witness
            else _infer_witness_section_top(lines, driver_top, width, height)
        )
        if witness_top is None:
            witness_candidates = [
                candidate for candidate in field_candidates
                if candidate["section"] == "Görgü Tanıkları"
            ]
            if witness_candidates:
                witness_field_top = min(
                    candidate["box"][1] for candidate in witness_candidates
                )
                witness_top = max(0, round(witness_field_top - height * 0.01))
        if witness_top is not None and witness_bottom > witness_top:
            region = _section_region(
                (0.04, 0.945), witness_top, witness_bottom, width, height
            )
            candidate = _section_candidate("Görgü Tanıkları", "Tüm bölüm", [region])
            if candidate:
                candidates.append(candidate)
                masked_regions.extend(candidate["boxes"])

    green_header = next(
        (header for header in headers if header["section"] == "Yeşil Kart"),
        None,
    )
    if green_header:
        green_top = green_header["box"][1]
        green_end = _green_card_end_y(lines, width, green_top, height)
        if green_end:
            narrative_y = _narrative_start_y(lines, width, green_top)
            if narrative_y and narrative_y > green_top:
                green_end = min(green_end, narrative_y)
            for column, bounds in GREEN_CARD_COLUMNS.items():
                region = _section_region(bounds, green_top, green_end, width, height)
                candidate = _section_candidate(
                    "Yeşil Kart", f"Tüm bölüm — {column}", [region]
                )
                if candidate:
                    candidates.append(candidate)
                    masked_regions.extend(candidate["boxes"])

    return candidates, masked_regions, preserved_regions


def find_redaction_candidates(lines, width, height):
    if width <= 0 or height <= 0:
        return []

    valid_lines = [
        line for line in lines
        if line.get("box")
        and len(line["box"]) == 4
        and line["box"][2] > line["box"][0]
        and line["box"][3] > line["box"][1]
    ]
    headings = _find_section_headings(valid_lines)
    section_anchors = []
    for line in valid_lines:
        box = line["box"]
        unique_fields = _field_matches(line.get("text", ""), None)
        section_anchors.extend(
            (((box[1] + box[3]) / 2, match["section"]) for match in unique_fields)
        )
    candidates = []

    for index, line in enumerate(valid_lines):
        box = line["box"]
        text = line.get("text", "")
        section = _section_for_line(line, headings, section_anchors, height)
        field_matches = _field_matches(text, section)
        if field_matches:
            for match in field_matches:
                candidate = _candidate_from_label(valid_lines, index, match, width, height)
                if candidate:
                    candidates.append(candidate)

    field_candidates = list(candidates)
    section_candidates, masked_regions, preserved_regions = (
        _find_section_mask_candidates(
            valid_lines, width, height, field_candidates
        )
    )
    for line in valid_lines:
        box = line["box"]
        text = line.get("text", "")
        if any(
            _box_coverage(box, candidate["box"]) >= 0.75
            for candidate in field_candidates
        ):
            continue
        for pattern, category in DIRECT_PATTERNS:
            for match in pattern.finditer(text):
                redaction_box = _matched_text_box(
                    text,
                    box,
                    match.start(),
                    match.end(),
                    width,
                    height,
                )
                if redaction_box:
                    candidates.append({
                        "box": redaction_box,
                        "category": category,
                        "field": category,
                        "section": "Metin içi",
                        "source": "regex",
                        "confidence": round(min(0.99, 0.75 + 0.2 * float(line.get("score", 1.0))), 2),
                    })
                break

    sections_masked = {candidate["section"] for candidate in section_candidates}
    filtered_candidates = []
    for candidate in candidates:
        if candidate["source"] != "regex" and candidate["section"] in sections_masked:
            continue
        if candidate["source"] == "regex" and any(
            _box_coverage(candidate["box"], region) >= 0.5
            for region in preserved_regions
        ):
            continue
        if any(
            _box_coverage(candidate["box"], region) >= 0.75
            for region in masked_regions
        ):
            continue
        filtered_candidates.append(candidate)

    deduplicated = []
    for candidate in section_candidates + filtered_candidates:
        duplicate_index = next(
            (
                index for index, existing in enumerate(deduplicated)
                if _intersection_over_union(candidate["box"], existing["box"]) >= 0.85
            ),
            None,
        )
        if duplicate_index is None:
            deduplicated.append(candidate)
        else:
            existing = deduplicated[duplicate_index]
            candidate_is_field = candidate["source"] != "regex"
            existing_is_field = existing["source"] != "regex"
            if (candidate_is_field and not existing_is_field) or (
                candidate_is_field == existing_is_field
                and candidate["confidence"] > existing["confidence"]
            ):
                deduplicated[duplicate_index] = candidate
    return deduplicated
