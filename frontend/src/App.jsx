import { Fragment, useEffect, useRef, useState } from "react";

// Canlıda ön yüz API ile aynı adresten sunulur; boş değer göreli adres (/api/...) demektir.
// Yerelde (npm run dev) varsayılan olarak http://localhost:8000 kullanılır.
const API_BASE = (import.meta.env.VITE_API_BASE ?? "http://localhost:8000").replace(/\/$/, "");
// Arka uç göreli adres (/outputs/...) döndürürse, ön yüz ayrı sitedeyse (Netlify) başına API adresi eklenir.
const mediaUrl = (u) => (u && u.startsWith("/") ? `${API_BASE}${u}` : u);
const directionLabels = { sola: "← Sola", saga: "→ Sağa", yukari: "↑ Yukarı", asagi: "↓ Aşağı" };
const axisDirections = { yatay: ["sola", "saga"], dikey: ["yukari", "asagi"] };
const maneuverOptions = [
  ["duz", "Düz devam"],
  ["saga_don", "Sağa dönüş"],
  ["sola_don", "Sola dönüş"],
  ["serit_degistir_sola", "Sola şerit değiştirme"],
  ["serit_degistir_saga", "Sağa şerit değiştirme"],
  ["duruyor", "Duruyor / bekliyor"],
];
const wrongLaneManeuvers = ["saga_don", "sola_don", "serit_degistir_sola", "serit_degistir_saga"];
const contactOptions = [
  ["on_sol", "Sol ön"],
  ["on_orta", "Ön orta"],
  ["on_sag", "Sağ ön"],
  ["sol_yan", "Sol yan"],
  ["sag_yan", "Sağ yan"],
  ["arka_sol", "Sol arka"],
  ["arka_orta", "Arka orta"],
  ["arka_sag", "Sağ arka"],
];
const contactLabel = Object.fromEntries(contactOptions);
const armOptions = [["ust", "Üst"], ["alt", "Alt"], ["sol", "Sol"], ["sag", "Sağ"]];
const matchLabels = {
  uyumlu: ["Tutanakla uyumlu", "Hesaplanan ilk temas, tutanağın 7. bölümündeki darbe yerleriyle aynı."],
  yakin: ["Komşu bölge", "Hesaplanan temas tutanaktaki darbe yerine komşu. Krokiyi ve 7. bölümü kontrol edin."],
  uyumsuz: ["Tutanakla uyumsuz", "Hesaplanan temas tutanakla uyuşmuyor. Yön, şerit veya manevra seçimlerini kontrol edin."],
};

const defaultRoad = (eksen) => ({ ad: "", eksen, tek_yon: false, akis_yonu: null, serit_sayisi: 2 });
const emptyScene = {
  kroki_gozlemi: "",
  kavsak_kollari: ["ust", "alt", "sol", "sag"],
  yollar: [defaultRoad("yatay"), defaultRoad("dikey")],
  araclar: [
    { etiket: "A", marka_model: "", yol: "", yon: "sola", serit: 0, manevra: "duz", hatali_serite_giris: false, tutanak_temas: "on_orta", renk_hex: null },
    { etiket: "B", marka_model: "", yol: "", yon: "sola", serit: 0, manevra: "duz", hatali_serite_giris: false, tutanak_temas: "on_orta", renk_hex: null },
  ],
  olay_ozeti: "",
};

const allowedDirections = (road) => (road?.tek_yon ? [road.akis_yonu] : axisDirections[road?.eksen || "yatay"]);
const laneCount = (road, direction) => {
  if (!road) return 1;
  if (road.tek_yon) return road.akis_yonu === direction ? road.serit_sayisi : 1;
  return Math.max(1, Math.floor(road.serit_sayisi / 2));
};

// Form her değiştiğinde sahneyi kendi içinde tutarlı tutar (geçersiz yön/şerit seçilemez).
function normalizeScene(scene) {
  const yollar = scene.yollar.map((road) => {
    const next = { ...road };
    if (next.tek_yon) {
      if (!axisDirections[next.eksen].includes(next.akis_yonu)) next.akis_yonu = axisDirections[next.eksen][0];
    } else {
      next.akis_yonu = null;
      if (next.serit_sayisi % 2) next.serit_sayisi = Math.min(4, next.serit_sayisi + 1);
    }
    return next;
  });
  const names = yollar.map((road) => road.ad);
  const araclar = scene.araclar.map((vehicle) => {
    const next = { ...vehicle };
    if (!names.includes(next.yol)) next.yol = names[0] ?? "";
    const road = yollar.find((item) => item.ad === next.yol) || yollar[0];
    const directions = allowedDirections(road);
    if (!directions.includes(next.yon)) next.yon = directions[0];
    next.serit = Math.min(Math.max(0, Number(next.serit) || 0), laneCount(road, next.yon) - 1);
    if (!wrongLaneManeuvers.includes(next.manevra)) next.hatali_serite_giris = false;
    return next;
  });
  return { ...scene, yollar, araclar };
}

const getCandidateBoxes = (candidate) => candidate.boxes || [candidate.box];

async function getErrorMessage(response, fallback) {
  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error(fallback);
  }
  const detail = Array.isArray(data.detail)
    ? data.detail.map((item) => String(item.msg || "").replace(/^Value error, /, "")).join(" ")
    : data.detail;
  throw new Error(detail || fallback);
}

function Field({ label, className = "", ...props }) {
  return (
    <label className={`field ${className}`.trim()}>
      <span>{label}</span>
      <input {...props} />
    </label>
  );
}

const vehicleClass = (vehicle) => (vehicle.etiket === "B" ? "veh-b" : "veh-a");
const FOUR_WAY_ARMS = ["ust", "alt", "sol", "sag"];
const T_JUNCTION_ARMS = ["sol", "sag", "alt"];
const manualSteps = ["Yollar ve kavşak", "Araçlar"];

// Krokide kullanılan, tutanak formuyla uyumlu kurallar: backend de aynı koşulları doğrular.
function sceneIssues(scene) {
  const issues = [];
  if (scene.yollar.length === 2) {
    const [first, second] = scene.yollar.map((road) => road.ad.trim());
    if (first && first === second) issues.push("İki yolun adı aynı olamaz; araçlar yolları adıyla eşleştirir.");
    const arms = scene.kavsak_kollari;
    const hasHorizontal = arms.some((arm) => arm === "sol" || arm === "sag");
    const hasVertical = arms.some((arm) => arm === "ust" || arm === "alt");
    if (arms.length < 3 || !hasHorizontal || !hasVertical) {
      issues.push("Kavşakta en az 3 kol olmalı: yatay yoldan (Sol/Sağ) ve dikey yoldan (Üst/Alt) en az birer kol seçin.");
    }
  }
  return issues;
}

/* ---------- Küçük SVG ikonlar ---------- */
function Icon({ size = 16, strokeWidth = 1.8, children }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {children}
    </svg>
  );
}
const CheckIcon = () => <Icon size={14} strokeWidth={2.6}><path d="m5 12.5 4.5 4.5L19 7.5" /></Icon>;
const AxisIcon = ({ axis }) => (
  <Icon size={15}>
    {axis === "dikey"
      ? <path d="M12 3v18M8 7l4-4 4 4M8 17l4 4 4-4" />
      : <path d="M3 12h18M7 8l-4 4 4 4M17 8l4 4-4 4" />}
  </Icon>
);
const OneWayIcon = () => <Icon size={15}><path d="M4 12h16M14 6l6 6-6 6" /></Icon>;
const TwoWayIcon = () => <Icon size={15}><path d="M4 8h16M16 4l4 4-4 4" /><path d="M20 16H4M8 12l-4 4 4 4" /></Icon>;
const SingleRoadGlyph = () => (
  <Icon size={30} strokeWidth={1.6}>
    <rect x="1.5" y="8" width="21" height="8" rx="1.5" fill="currentColor" fillOpacity=".16" />
    <path d="M3 12h18" strokeDasharray="3 3" strokeWidth="1.4" />
  </Icon>
);
const CrossGlyph = () => (
  <Icon size={30} strokeWidth={1.6}>
    <path d="M9 2.5h6V9h6.5v6H15v6.5H9V15H2.5V9H9z" fill="currentColor" fillOpacity=".16" />
    <path d="M12 3.5v17M3.5 12h17" strokeDasharray="2.5 3" strokeWidth="1.3" />
  </Icon>
);
function ManeuverIcon({ type }) {
  const shapes = {
    duz: <><path d="M12 20V5" /><path d="m7 10 5-5 5 5" /></>,
    saga_don: <><path d="M6 20v-7a4 4 0 0 1 4-4h8" /><path d="m14.5 5 3.5 4-3.5 4" /></>,
    sola_don: <><path d="M18 20v-7a4 4 0 0 0-4-4H6" /><path d="M9.5 5 6 9l3.5 4" /></>,
    serit_degistir_sola: <><path d="M16 20v-4l-8-6V5" /><path d="m4.5 8.5 3.5-3.5 3.5 3.5" /></>,
    serit_degistir_saga: <><path d="M8 20v-4l8-6V5" /><path d="m12.5 8.5 3.5-3.5 3.5 3.5" /></>,
    duruyor: <><path d="M8.5 5v14" /><path d="M15.5 5v14" /></>,
  };
  return <Icon size={17}>{shapes[type]}</Icon>;
}

/* ---------- Genel kontroller ---------- */
// Seçenekli düğme grubu: radiogroup (ok tuşlarıyla gezinilir). variant: "pills" | "cards" | "chips".
function Segmented({ label, hint, value, onChange, options, disabled, className = "", variant = "pills" }) {
  const refs = useRef([]);
  const selectedIndex = options.findIndex((option) => option.value === value);
  const tabStop = selectedIndex >= 0 ? selectedIndex : options.findIndex((option) => !option.disabled);

  const handleKeyDown = (event, index) => {
    const delta = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (!delta) return;
    event.preventDefault();
    let next = index;
    for (let step = 0; step < options.length; step += 1) {
      next = (next + delta + options.length) % options.length;
      if (!options[next].disabled) break;
    }
    if (next !== index && !options[next].disabled) {
      onChange(options[next].value);
      refs.current[next]?.focus();
    }
  };

  return (
    <div className={`field seg-field ${className}`}>
      <span className="field-label">{label}</span>
      <div className={`segmented ${variant} ${disabled ? "is-disabled" : ""}`} role="radiogroup" aria-label={label}>
        {options.map((option, index) => (
          <button
            type="button"
            key={option.value}
            role="radio"
            aria-checked={option.value === value}
            ref={(node) => { refs.current[index] = node; }}
            tabIndex={index === tabStop ? 0 : -1}
            className={`seg-btn ${option.value === value ? "selected" : ""}`}
            disabled={disabled || option.disabled}
            title={option.title}
            onClick={() => onChange(option.value)}
            onKeyDown={(event) => handleKeyDown(event, index)}
          >
            {option.icon && <span className="seg-icon">{option.icon}</span>}
            <span className="seg-text">
              <span className="seg-name">{option.label}</span>
              {option.desc && <small className="seg-desc">{option.desc}</small>}
            </span>
          </button>
        ))}
      </div>
      {hint && <small className="field-hint">{hint}</small>}
    </div>
  );
}

// Alt adım göstergesi: bağlantı çizgisi, aktif vurgu, tamamlananlarda ✓; adımlara tıklanabilir.
function SubStepper({ steps, current, onGo }) {
  return (
    <nav className="substeps" aria-label="Manuel giriş adımları">
      {steps.map((label, index) => {
        const state = index === current ? "current" : index < current ? "complete" : "upcoming";
        return (
          <Fragment key={label}>
            {index > 0 && <span className={`substep-line ${index <= current ? "filled" : ""}`} aria-hidden="true" />}
            <button type="button" className={`substep ${state}`} aria-current={index === current ? "step" : undefined} onClick={() => onGo(index)}>
              <span className="substep-dot">{state === "complete" ? <CheckIcon /> : index + 1}</span>
              <span className="substep-text"><small>Adım {index + 1}</small><strong>{label}</strong></span>
            </button>
          </Fragment>
        );
      })}
    </nav>
  );
}

/* ---------- Adım 1: yollar ve kavşak ---------- */
function ArmPicker({ arms, onToggle, onPreset, disabled }) {
  const geometry = {
    ust: { x: 80, y: 6, w: 60, h: 74, label: "Üst", tx: 110, ty: 38 },
    alt: { x: 80, y: 140, w: 60, h: 74, label: "Alt", tx: 110, ty: 172 },
    sol: { x: 6, y: 80, w: 74, h: 60, label: "Sol", tx: 43, ty: 108 },
    sag: { x: 140, y: 80, w: 74, h: 60, label: "Sağ", tx: 177, ty: 108 },
  };
  return (
    <section className="arm-card">
      <svg className={`arm-svg ${disabled ? "disabled" : ""}`} viewBox="0 0 220 220" role="group" aria-label="Kavşak kolları">
        <rect className="arm-core" x="80" y="80" width="60" height="60" />
        {FOUR_WAY_ARMS.map((arm) => {
          const item = geometry[arm];
          const on = arms.includes(arm);
          return (
            <g
              key={arm}
              className={`arm ${on ? "on" : ""}`}
              role="checkbox"
              aria-checked={on}
              aria-label={`${item.label} kol`}
              aria-disabled={disabled || undefined}
              tabIndex={disabled ? -1 : 0}
              onClick={() => !disabled && onToggle(arm)}
              onKeyDown={(event) => {
                if (!disabled && (event.key === "Enter" || event.key === " ")) {
                  event.preventDefault();
                  onToggle(arm);
                }
              }}
            >
              <rect x={item.x} y={item.y} width={item.w} height={item.h} rx="3" />
              <text x={item.tx} y={item.ty}>{item.label}</text>
              <text className="arm-mark" x={item.tx} y={item.ty + 19}>{on ? "✓" : "+"}</text>
            </g>
          );
        })}
      </svg>
      <div className="arm-card-text">
        <span className="field-label">Krokide çizilen kavşak kolları</span>
        <p>Kola tıklayarak ekleyin ya da kaldırın. Krokinizde hangi kollar çizili ise onları seçin.</p>
        <div className="arm-presets" role="group" aria-label="Hazır kavşak türleri">
          <button type="button" className={`chip-button ${arms.length === 4 ? "selected" : ""}`} aria-pressed={arms.length === 4} disabled={disabled} onClick={() => onPreset(FOUR_WAY_ARMS)}>4'lü kavşak</button>
          <button type="button" className={`chip-button ${arms.length === 3 ? "selected" : ""}`} aria-pressed={arms.length === 3} disabled={disabled} onClick={() => onPreset(T_JUNCTION_ARMS)}>T kavşak</button>
        </div>
        <small className="field-hint">Dört yol kavşakta dört, T kavşakta üç kol seçilir.</small>
      </div>
    </section>
  );
}

function RoadCard({ road, index, twoRoads, disabled, onChange }) {
  const title = twoRoads ? (road.eksen === "yatay" ? "Krokide yatay çizilen yol" : "Krokide dikey çizilen yol") : "Yol";
  const laneOptions = [1, 2, 3, 4].map((count) => ({
    value: count,
    label: String(count),
    disabled: !road.tek_yon && count % 2 === 1,
    title: !road.tek_yon && count % 2 === 1 ? "Çift yönlü yolda şerit sayısı çift olmalı" : `${count} şerit`,
  }));
  const cells = [];
  if (!twoRoads) {
    cells.push((cls) => (
      <Segmented key="eksen" className={cls} label="Krokideki ekseni" value={road.eksen} disabled={disabled} onChange={(value) => onChange({ eksen: value })}
        options={[{ value: "yatay", label: "Yatay", icon: <AxisIcon axis="yatay" /> }, { value: "dikey", label: "Dikey", icon: <AxisIcon axis="dikey" /> }]} />
    ));
  }
  cells.push((cls) => (
    <Segmented key="trafik" className={cls} label="Trafik" value={road.tek_yon ? "tek" : "cift"} disabled={disabled} onChange={(value) => onChange({ tek_yon: value === "tek" })}
      options={[{ value: "tek", label: "Tek yönlü", icon: <OneWayIcon /> }, { value: "cift", label: "Çift yönlü", icon: <TwoWayIcon /> }]} />
  ));
  if (road.tek_yon) {
    cells.push((cls) => (
      <Segmented key="akis" className={cls} label="Akış yönü (krokideki oklar)" value={road.akis_yonu} disabled={disabled} onChange={(value) => onChange({ akis_yonu: value })}
        options={axisDirections[road.eksen].map((direction) => ({ value: direction, label: directionLabels[direction] }))} />
    ));
  }
  cells.push((cls) => (
    <Segmented key="serit" className={cls} label="Toplam şerit" value={road.serit_sayisi} disabled={disabled} onChange={(value) => onChange({ serit_sayisi: value })} options={laneOptions}
      hint={road.tek_yon ? `${road.serit_sayisi} şerit, hepsi aynı yönde` : `${road.serit_sayisi} şerit: her yönde ${road.serit_sayisi / 2}`} />
  ));
  const oddCount = cells.length % 2 === 1;

  return (
    <section className="road-card">
      <header className="road-card-head">
        <span className="road-axis"><AxisIcon axis={road.eksen} /></span>
        <h3><span className="road-no">{index + 1}</span>{title}</h3>
        <span className="road-badge">{road.tek_yon ? "Tek yönlü" : "Çift yönlü"} · {road.serit_sayisi} şerit</span>
      </header>
      <div className="road-card-body">
        <div className="form-grid">
          <Field className="field-wide" label="Yol adı" placeholder="Örn. Ergenekon Cd." value={road.ad} disabled={disabled} onChange={(event) => onChange({ ad: event.target.value })} required pattern=".*\S.*" title="Yol adı boş olamaz" />
          {cells.map((render, cellIndex) => render(oddCount && cellIndex === cells.length - 1 ? "field-wide" : ""))}
        </div>
      </div>
    </section>
  );
}

function SceneRoadsForm({ scene, onChange, disabled }) {
  const twoRoads = scene.yollar.length === 2;
  const update = (patch) => onChange(normalizeScene({ ...scene, ...patch }));
  const updateRoad = (index, patch) => {
    const oldName = scene.yollar[index].ad;
    const yollar = scene.yollar.map((road, roadIndex) => (roadIndex === index ? { ...road, ...patch } : road));
    const araclar = "ad" in patch
      ? scene.araclar.map((vehicle) => (vehicle.yol === oldName ? { ...vehicle, yol: patch.ad } : vehicle))
      : scene.araclar;
    update({ yollar, araclar });
  };
  const toggleIntersection = (checked) => {
    if (checked) {
      update({ yollar: [{ ...scene.yollar[0], eksen: "yatay" }, defaultRoad("dikey")], kavsak_kollari: ["ust", "alt", "sol", "sag"] });
    } else {
      update({ yollar: [scene.yollar[0]] });
    }
  };
  const setArms = (arms) => update({ kavsak_kollari: armOptions.map(([arm]) => arm).filter((arm) => arms.includes(arm)) });
  const toggleArm = (arm) => setArms(
    scene.kavsak_kollari.includes(arm) ? scene.kavsak_kollari.filter((item) => item !== arm) : [...scene.kavsak_kollari, arm],
  );
  const issues = sceneIssues(scene);

  return (
    <div className="scene-form">
      <Segmented
        variant="cards"
        label="Kaza yeri"
        value={twoRoads ? "kavsak" : "tek"}
        disabled={disabled}
        onChange={(value) => {
          if ((value === "kavsak") !== twoRoads) toggleIntersection(value === "kavsak");
        }}
        options={[
          { value: "tek", label: "Tek yol", desc: "Kaza tek bir yol üzerinde", icon: <SingleRoadGlyph /> },
          { value: "kavsak", label: "Kavşak (İki yol)", desc: "Krokide iki yol kesişiyor", icon: <CrossGlyph /> },
        ]}
      />
      {scene.yollar.map((road, index) => (
        <RoadCard key={`${road.eksen}-${index}`} road={road} index={index} twoRoads={twoRoads} disabled={disabled} onChange={(patch) => updateRoad(index, patch)} />
      ))}
      {twoRoads && <ArmPicker arms={scene.kavsak_kollari} disabled={disabled} onToggle={toggleArm} onPreset={setArms} />}
      {issues.length > 0 && (
        <div className="form-warning" role="status">
          <span className="warning-mark" aria-hidden="true">!</span>
          <div>{issues.map((issue) => <p key={issue}>{issue}</p>)}</div>
        </div>
      )}
    </div>
  );
}

/* ---------- Adım 2: araçlar ---------- */
const impactSpots = {
  on_sol: [29, 11], on_orta: [50, 5], on_sag: [71, 11],
  sol_yan: [16, 50], sag_yan: [84, 50],
  arka_sol: [29, 89], arka_orta: [50, 95], arka_sag: [71, 89],
};

function CarTopView() {
  return (
    <svg className="impact-car" viewBox="0 0 100 130" aria-hidden="true">
      <rect className="car-wheel" x="15" y="22" width="9" height="20" rx="3" />
      <rect className="car-wheel" x="76" y="22" width="9" height="20" rx="3" />
      <rect className="car-wheel" x="15" y="88" width="9" height="20" rx="3" />
      <rect className="car-wheel" x="76" y="88" width="9" height="20" rx="3" />
      <rect className="car-body" x="22" y="5" width="56" height="120" rx="20" />
      <rect className="car-light" x="28" y="9" width="10" height="4" rx="2" />
      <rect className="car-light" x="62" y="9" width="10" height="4" rx="2" />
      <rect className="car-tail" x="28" y="117" width="10" height="4" rx="2" />
      <rect className="car-tail" x="62" y="117" width="10" height="4" rx="2" />
      <text className="car-text" x="50" y="26" textAnchor="middle">ÖN</text>
      <path className="car-glass" d="M31 34q19-8 38 0l-3 15H34z" />
      <rect className="car-roof" x="33" y="52" width="34" height="28" rx="5" />
      <path className="car-glass" d="M34 83h32l3 12q-19 6-38 0z" />
      <text className="car-text" x="50" y="112" textAnchor="middle">ARKA</text>
    </svg>
  );
}

function ImpactPicker({ value, onChange, disabled }) {
  const label = "Tutanaktaki darbe yeri (7. bölüm)";
  return (
    <div className="field field-wide impact-field">
      <span className="field-label">{label}</span>
      <div className="impact-body">
        <div className="impact-stage" role="group" aria-label={label}>
          <CarTopView />
          {contactOptions.map(([key, text]) => (
            <button
              type="button"
              key={key}
              aria-pressed={value === key}
              aria-label={text}
              data-label={text}
              className={`impact-dot ${value === key ? "selected" : ""}`}
              style={{ left: `${impactSpots[key][0]}%`, top: `${impactSpots[key][1]}%` }}
              disabled={disabled}
              onClick={() => onChange(key)}
            />
          ))}
        </div>
        <div className="impact-info">
          <small>Seçili darbe yeri</small>
          <strong>{contactLabel[value] || "—"}</strong>
          <span>Aracın üstten görünümü; ön taraf yukarıda. Tutanağın 7. bölümünde işaretli oka karşılık gelen noktaya tıklayın.</span>
        </div>
      </div>
    </div>
  );
}

function SceneVehicleFields({ vehicle, roads, onChange, disabled }) {
  const roadIndex = Math.max(0, roads.findIndex((item) => item.ad === vehicle.yol));
  const road = roads[roadIndex];
  const update = (patch) => onChange({ ...vehicle, ...patch });
  const lanes = Math.max(1, laneCount(road, vehicle.yon));
  const directions = allowedDirections(road);
  const summary = [`${vehicle.serit + 1}. şerit`, directionLabels[vehicle.yon], contactLabel[vehicle.tutanak_temas]].filter(Boolean).join(" · ");

  return (
    <section className={`vehicle-form vehicle-card ${vehicleClass(vehicle)}`}>
      <header className="vehicle-heading">
        <span className="vehicle-index">{vehicle.etiket}</span>
        <h3>Araç {vehicle.etiket}</h3>
        <span className="veh-summary" aria-live="polite">{summary}</span>
      </header>
      <div className="form-grid">
        <Field className="field-wide" label="Marka / model" placeholder="Örn. Volkswagen Golf" value={vehicle.marka_model} disabled={disabled} onChange={(event) => update({ marka_model: event.target.value })} required />
        {roads.length > 1 && (
          <Segmented
            className="field-wide"
            label="Kazadan önce bulunduğu yol"
            value={roadIndex}
            disabled={disabled}
            onChange={(index) => update({ yol: roads[index].ad })}
            options={roads.map((item, index) => ({ value: index, label: item.ad || `Yol ${index + 1}`, icon: <AxisIcon axis={item.eksen} /> }))}
          />
        )}
        <Segmented
          label="Hareket yönü (krokideki ok)"
          value={vehicle.yon}
          disabled={disabled}
          onChange={(value) => update({ yon: value })}
          options={directions.map((direction) => ({ value: direction, label: directionLabels[direction] }))}
          hint={directions.length === 1 ? "Tek yönlü yol: yön sabit" : undefined}
        />
        <Segmented
          label={road?.eksen === "dikey" ? "Şerit (soldan sırayla)" : "Şerit (üstten sırayla)"}
          value={vehicle.serit}
          disabled={disabled}
          onChange={(value) => update({ serit: value })}
          options={Array.from({ length: lanes }, (_, index) => ({ value: index, label: `${index + 1}. şerit` }))}
        />
        <ImpactPicker value={vehicle.tutanak_temas} disabled={disabled} onChange={(value) => update({ tutanak_temas: value })} />
        <Segmented
          variant="chips"
          className="field-wide"
          label="Kazadan hemen önceki manevra"
          value={vehicle.manevra}
          disabled={disabled}
          onChange={(value) => update({ manevra: value })}
          options={maneuverOptions.map(([value, text]) => ({ value, label: text, icon: <ManeuverIcon type={value} /> }))}
        />
        {wrongLaneManeuvers.includes(vehicle.manevra) && (
          <label className="toggle-field field-wide">
            <input type="checkbox" checked={vehicle.hatali_serite_giris} disabled={disabled} onChange={(event) => update({ hatali_serite_giris: event.target.checked })} />
            <span className="toggle-track" aria-hidden="true" />
            <span>Karşı yön şeridine girdi <small>(geniş dönüş / ters şerit)</small></span>
          </label>
        )}
      </div>
    </section>
  );
}

function SceneVehiclesForm({ scene, onChange, disabled }) {
  const updateVehicle = (index, vehicle) => onChange(normalizeScene({
    ...scene,
    araclar: scene.araclar.map((item, itemIndex) => (itemIndex === index ? vehicle : item)),
  }));
  return (
    <div className="scene-form">
      {scene.araclar.map((vehicle, index) => (
        <SceneVehicleFields key={vehicle.etiket} vehicle={vehicle} roads={scene.yollar} disabled={disabled} onChange={(value) => updateVehicle(index, value)} />
      ))}
    </div>
  );
}

/* ---------- Canlı şematik kroki ---------- */
const SK = { size: 320, c: 160, lane: 20 };
const SK_DIR = { saga: [1, 0, 0], asagi: [0, 1, 90], sola: [-1, 0, 180], yukari: [0, -1, 270] };
// Araç gövdesi +x yönüne bakar (ön = +x); sol taraf −y.
const SK_IMPACT = {
  on_sol: [11, -4], on_orta: [11, 0], on_sag: [11, 4],
  sol_yan: [0, -6], sag_yan: [0, 6],
  arka_sol: [-11, -4], arka_orta: [-11, 0], arka_sag: [-11, 4],
};

// Backend `seritler` ile aynı düzen: yatayda üst yarı sola, alt yarı sağa; dikeyde sol yarı aşağı, sağ yarı yukarı.
function laneDirections(road) {
  const count = road.serit_sayisi;
  if (road.tek_yon) return Array(count).fill(road.akis_yonu || axisDirections[road.eksen][0]);
  const [first, second] = road.eksen === "yatay" ? ["sola", "saga"] : ["asagi", "yukari"];
  return Array.from({ length: count }, (_, index) => (index < count / 2 ? first : second));
}

function laneCenter(road, direction, index) {
  const count = road.serit_sayisi;
  const same = laneDirections(road)
    .map((laneDirection, laneIndex) => [laneDirection, (-(count - 1) / 2 + laneIndex) * SK.lane])
    .filter(([laneDirection]) => laneDirection === direction)
    .map(([, offset]) => offset);
  return same.length ? same[Math.min(index, same.length - 1)] : 0;
}

function sketchSegments(road, scene) {
  const { size, c, lane } = SK;
  if (scene.yollar.length === 1) return [[0, size]];
  const other = scene.yollar.find((item) => item !== road);
  const half = other ? (other.serit_sayisi * lane) / 2 : 0;
  const [startArm, endArm] = road.eksen === "yatay" ? ["sol", "sag"] : ["ust", "alt"];
  const segments = [];
  if (scene.kavsak_kollari.includes(startArm)) segments.push([0, c - half]);
  if (scene.kavsak_kollari.includes(endArm)) segments.push([c + half, size]);
  return segments;
}

function SketchRoad({ road, segments }) {
  const { c, lane } = SK;
  const horizontal = road.eksen === "yatay";
  const count = road.serit_sayisi;
  const width = count * lane;
  const directions = laneDirections(road);
  const at = (along, across) => (horizontal ? [along, across] : [across, along]);
  const line = (from, to, across, className, key) => {
    const [x1, y1] = at(from, across);
    const [x2, y2] = at(to, across);
    return <line key={key} x1={x1} y1={y1} x2={x2} y2={y2} className={className} />;
  };
  return (
    <g>
      {segments.map(([from, to], segmentIndex) => (
        <g key={segmentIndex}>
          <rect
            className="sk-road"
            x={horizontal ? from : c - width / 2}
            y={horizontal ? c - width / 2 : from}
            width={horizontal ? to - from : width}
            height={horizontal ? width : to - from}
          />
          {line(from, to, c - width / 2 + 0.8, "sk-edge", "edge-1")}
          {line(from, to, c + width / 2 - 0.8, "sk-edge", "edge-2")}
          {Array.from({ length: count - 1 }, (_, boundary) => {
            const across = c - width / 2 + (boundary + 1) * lane;
            const isCenter = !road.tek_yon && boundary + 1 === count / 2;
            return (
              <Fragment key={boundary}>
                {isCenter
                  ? [line(from, to, across - 1.3, "sk-center", "center-1"), line(from, to, across + 1.3, "sk-center", "center-2")]
                  : line(from, to, across, "sk-dash", "dash")}
              </Fragment>
            );
          })}
          {to - from > 50 && directions.map((direction, laneIndex) => {
            const [x, y] = at((from + to) / 2, c - width / 2 + (laneIndex + 0.5) * lane);
            return <path key={laneIndex} className="sk-arrow" d="M-5 0H5M2 -3 5 0 2 3" transform={`translate(${x} ${y}) rotate(${SK_DIR[direction][2]})`} />;
          })}
        </g>
      ))}
    </g>
  );
}

function SketchName({ road, index, segments, twoRoads }) {
  const { size, c, lane } = SK;
  const width = road.serit_sayisi * lane;
  const raw = (road.ad || "").trim();
  const shown = raw ? (raw.length > 22 ? `${raw.slice(0, 21)}…` : raw) : `Yol ${index + 1}`;
  if (!segments.length) return null;
  const fromStart = segments[0][0] === 0;
  const className = `sk-name ${raw ? "" : "placeholder"}`;
  if (road.eksen === "yatay") {
    return <text className={className} x={fromStart ? 8 : size - 8} y={c - width / 2 - 7} textAnchor={fromStart ? "start" : "end"}>{shown}</text>;
  }
  const y = twoRoads && fromStart ? segments[0][1] - 8 : size - 8;
  return <text className={className} transform={`translate(${c - width / 2 - 7} ${y}) rotate(-90)`}>{shown}</text>;
}

function placeVehicles(scene) {
  const { size, c, lane } = SK;
  const twoRoads = scene.yollar.length === 2;
  const used = {};
  return scene.araclar.map((vehicle) => {
    const road = scene.yollar.find((item) => item.ad === vehicle.yol) || scene.yollar[0];
    const direction = SK_DIR[vehicle.yon] ? vehicle.yon : allowedDirections(road)[0];
    const [dx, dy, angle] = SK_DIR[direction];
    const horizontal = road.eksen === "yatay";
    const other = twoRoads ? scene.yollar.find((item) => item !== road) : null;
    const base = other ? (other.serit_sayisi * lane) / 2 + 34 : 64;
    const key = `${scene.yollar.indexOf(road)}-${direction}-${vehicle.serit}`;
    used[key] = (used[key] ?? -1) + 1;
    const distance = base + used[key] * 32;
    const offset = laneCenter(road, direction, vehicle.serit);
    const clamp = (value) => Math.min(size - 16, Math.max(16, value));
    return {
      vehicle,
      angle,
      x: clamp(horizontal ? c - dx * distance : c + offset),
      y: clamp(horizontal ? c + offset : c - dy * distance),
    };
  });
}

function LiveSketch({ scene, step }) {
  const { size, c, lane } = SK;
  const twoRoads = scene.yollar.length === 2;
  const horizontal = scene.yollar.find((road) => road.eksen === "yatay");
  const vertical = scene.yollar.find((road) => road.eksen === "dikey");
  const placed = step === 1 ? placeVehicles(scene) : [];

  return (
    <aside className="live-sketch" aria-label="Canlı kroki">
      <div className="live-sketch-head">
        <h3>Canlı kroki</h3>
        <span className="live-badge">Anlık güncellenir</span>
      </div>
      <svg className="sketch-svg" viewBox={`0 0 ${size} ${size}`} role="img" aria-label="Girilen bilgilere göre çizilen şematik kaza yeri krokisi">
        <defs>
          <pattern id="sk-grid" width="20" height="20" patternUnits="userSpaceOnUse"><path d="M20 0H0V20" fill="none" className="sk-grid-line" /></pattern>
        </defs>
        <rect className="sk-bg" width={size} height={size} />
        <rect width={size} height={size} fill="url(#sk-grid)" />
        {scene.yollar.map((road) => <SketchRoad key={road.eksen} road={road} segments={sketchSegments(road, scene)} />)}
        {twoRoads && horizontal && vertical && (
          <rect className="sk-road" x={c - (vertical.serit_sayisi * lane) / 2} y={c - (horizontal.serit_sayisi * lane) / 2} width={vertical.serit_sayisi * lane} height={horizontal.serit_sayisi * lane} />
        )}
        {scene.yollar.map((road, index) => <SketchName key={`name-${road.eksen}`} road={road} index={index} segments={sketchSegments(road, scene)} twoRoads={twoRoads} />)}
        {placed.map(({ vehicle, x, y, angle }) => {
          const [ix, iy] = SK_IMPACT[vehicle.tutanak_temas] || [0, 0];
          return (
            <g key={vehicle.etiket} className={`sk-vehicle ${vehicleClass(vehicle)}`} style={{ transform: `translate(${x}px, ${y}px) rotate(${angle}deg) scale(1.2)` }}>
              <path className="sk-vdir" d="M15 0H26M22.5 -3.2 26 0 22.5 3.2" />
              <rect className="sk-vbody" x="-12" y="-6" width="24" height="12" rx="3.5" />
              <rect className="sk-vglass" x="3" y="-4.4" width="5" height="8.8" rx="1.5" />
              <text className="sk-vlabel" textAnchor="middle" dominantBaseline="central" style={{ transform: `translate(-3px, 0) rotate(${-angle}deg)` }}>{vehicle.etiket}</text>
              <circle className="sk-impact" cx={ix} cy={iy} r="2.4" />
            </g>
          );
        })}
      </svg>
      {step === 1 ? (
        <ul className="sketch-legend">
          {scene.araclar.map((vehicle) => (
            <li key={vehicle.etiket} className={vehicleClass(vehicle)}><i aria-hidden="true" />Araç {vehicle.etiket}</li>
          ))}
          <li className="legend-impact"><i aria-hidden="true" />Darbe yeri</li>
        </ul>
      ) : null}
      <p className="sketch-note">
        {step === 1
          ? "Araçlar seçtiğiniz yol, şerit ve yönde yerleşir; ok gidiş yönünü, beyaz nokta darbe yerini gösterir."
          : "Seçtiğiniz yollar, şeritler ve kavşak kolları burada canlı çizilir."}
      </p>
    </aside>
  );
}

export default function App() {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [file, setFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [imageSize, setImageSize] = useState(null);
  const [zoomOpen, setZoomOpen] = useState(false);
  const [zoomLevel, setZoomLevel] = useState(1);
  const [candidates, setCandidates] = useState([]);
  const [manualMasks, setManualMasks] = useState([]);
  const [drawingMask, setDrawingMask] = useState(false);
  const [dragBox, setDragBox] = useState(null);
  const drawStart = useRef(null);
  const maskGesture = useRef(false);
  const [privacyConfirmed, setPrivacyConfirmed] = useState(false);
  const [intakeMode, setIntakeMode] = useState("report");
  const [manualStep, setManualStep] = useState(0);
  const [manualScene, setManualScene] = useState(emptyScene);
  const manualFormRef = useRef(null);
  const zoomTriggerRef = useRef(null);
  const zoomCloseRef = useRef(null);
  const [jobId, setJobId] = useState(null);
  const [status, setStatus] = useState("idle");
  const [scene, setScene] = useState(null);
  const [previewImage, setPreviewImage] = useState(null);
  const [previewStale, setPreviewStale] = useState(false);
  const [report, setReport] = useState(null);
  const [analysisModel, setAnalysisModel] = useState(null);
  const [videoUrl, setVideoUrl] = useState(null);
  const [video3dUrl, setVideo3dUrl] = useState(null);
  const [activeVideo, setActiveVideo] = useState("3b");
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!previewUrl) return undefined;
    return () => URL.revokeObjectURL(previewUrl);
  }, [previewUrl]);

  useEffect(() => {
    if (!zoomOpen) return undefined;
    const previousOverflow = document.body.style.overflow;
    const zoomTrigger = zoomTriggerRef.current;
    const handleKeyDown = (event) => {
      if (event.key === "Escape") setZoomOpen(false);
    };
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", handleKeyDown);
    zoomCloseRef.current?.focus();
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", handleKeyDown);
      zoomTrigger?.focus();
    };
  }, [zoomOpen]);

  useEffect(() => {
    if (status !== "rendering" || !jobId) return undefined;
    const interval = setInterval(async () => {
      try {
        const response = await fetch(`${API_BASE}/api/status/${jobId}`);
        if (!response.ok) throw new Error("Render durumu sorgulanamadı; yeniden denenecek.");
        setError(null);
        const data = await response.json();
        if (data.status === "completed") {
          setVideoUrl(mediaUrl(data.video_url));
          setVideo3dUrl(mediaUrl(data.video_3b_url));
          setReport(data.rapor);
          setStatus("completed");
        } else if (data.status === "failed") {
          setError(data.error || "Video üretimi sırasında hata oluştu.");
          setStatus("failed");
        }
      } catch (pollError) {
        setError(pollError.message || "Render durumu sorgulanamadı; yeniden denenecek.");
      }
    }, 2000);
    return () => clearInterval(interval);
  }, [status, jobId]);

  const resetAnalysis = () => {
    setJobId(null);
    setScene(null);
    setPreviewImage(null);
    setPreviewStale(false);
    setReport(null);
    setAnalysisModel(null);
    setVideoUrl(null);
    setVideo3dUrl(null);
    setError(null);
    setStatus("idle");
  };

  const startNewReconstruction = () => {
    resetAnalysis();
    setMobileMenuOpen(false);
    setFile(null);
    setPreviewUrl(null);
    setImageSize(null);
    setZoomOpen(false);
    setCandidates([]);
    setManualMasks([]);
    setDrawingMask(false);
    setDragBox(null);
    drawStart.current = null;
    setPrivacyConfirmed(false);
    setIntakeMode("report");
    setManualStep(0);
    setManualScene(emptyScene);
  };

  const handleSelectedFile = (selected) => {
    if (!selected) return;
    setFile(selected);
    setPreviewUrl(URL.createObjectURL(selected));
    setImageSize(null);
    setZoomOpen(false);
    setCandidates([]);
    setManualMasks([]);
    setDrawingMask(false);
    setDragBox(null);
    drawStart.current = null;
    setPrivacyConfirmed(false);
    resetAnalysis();
  };

  const handleFileChange = (event) => handleSelectedFile(event.target.files?.[0]);

  const handleInspect = async () => {
    if (!file) return;
    setError(null);
    setStatus("inspecting");
    const formData = new FormData();
    formData.append("file", file);
    try {
      const response = await fetch(`${API_BASE}/api/inspect`, { method: "POST", body: formData });
      if (!response.ok) throw await getErrorMessage(response, "Tutanak incelenemedi.");
      const data = await response.json();
      setImageSize({ width: data.width, height: data.height });
      setCandidates(
        data.candidates.map((candidate, index) => ({
          ...candidate,
          id: `candidate-${index}`,
          selected: true,
        })),
      );
      setStatus("idle");
    } catch (inspectionError) {
      setError(inspectionError.message);
      setStatus("failed");
    }
  };

  const handleReportAnalyze = async () => {
    if (!file || !privacyConfirmed || !imageSize) return;
    setError(null);
    setStatus("analyzing");
    const selectedBoxes = [
      ...candidates
        .filter((candidate) => candidate.selected)
        .flatMap(getCandidateBoxes),
      ...manualMasks,
    ];
    const formData = new FormData();
    formData.append("file", file);
    formData.append("redactions", JSON.stringify(selectedBoxes));
    formData.append("privacy_confirmed", "true");
    try {
      const response = await fetch(`${API_BASE}/api/analyze`, { method: "POST", body: formData });
      if (!response.ok) throw await getErrorMessage(response, "Tutanak analiz edilemedi.");
      applyAnalysis(await response.json());
    } catch (analysisError) {
      setError(analysisError.message);
      setStatus("failed");
    }
  };

  const applyAnalysis = (data) => {
    setJobId(data.job_id);
    setScene(data.sahne);
    setPreviewImage(mediaUrl(data.onizleme_url));
    setAnalysisModel(data.model);
    setPreviewStale(false);
    setReport(null);
    setVideoUrl(null);
    setVideo3dUrl(null);
    setStatus("analyzed");
  };

  // Geriye her zaman dönülür; ileri giderken mevcut adımın doğrulaması geçmelidir.
  const goToStep = (index) => {
    if (index === manualStep || index < 0 || index >= manualSteps.length) return;
    if (index > manualStep) {
      const section = manualFormRef.current?.querySelector(".manual-step-content");
      const invalid = section?.querySelector("input:invalid, textarea:invalid, select:invalid");
      if (invalid) {
        invalid.reportValidity();
        return;
      }
      if (sceneIssues(manualScene).length) {
        section?.querySelector(".form-warning")?.scrollIntoView({ block: "center", behavior: "smooth" });
        return;
      }
    }
    setManualStep(index);
    const form = manualFormRef.current;
    if (form && form.getBoundingClientRect().top < 0) form.scrollIntoView({ block: "start", behavior: "smooth" });
  };

  const handleManualSubmit = async (event) => {
    event.preventDefault();
    setError(null);
    setStatus("analyzing");
    try {
      const response = await fetch(`${API_BASE}/api/analyze/manual`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(manualScene),
      });
      if (!response.ok) throw await getErrorMessage(response, "Manuel kaza bilgileri işlenemedi.");
      applyAnalysis(await response.json());
    } catch (analysisError) {
      setError(analysisError.message);
      setStatus("failed");
    }
  };

  const updateScene = (next) => {
    setScene(next);
    setPreviewStale(true);
  };

  // Düzeltilen sahnenin statik önizlemesini sunucuda yeniden çizer (video üretmeden).
  const handlePreview = async () => {
    if (!jobId || !scene) return;
    setError(null);
    setStatus("previewing");
    try {
      const response = await fetch(`${API_BASE}/api/preview/${jobId}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sahne: scene }),
      });
      if (!response.ok) throw await getErrorMessage(response, "Önizleme güncellenemedi.");
      const data = await response.json();
      setScene(data.sahne);
      setPreviewImage(mediaUrl(data.onizleme_url));
      setPreviewStale(false);
      setVideoUrl(null);
      setVideo3dUrl(null);
      setReport(null);
    } catch (previewError) {
      setError(previewError.message);
    }
    setStatus("analyzed");
  };

  const handleRender = async () => {
    if (!jobId || !scene) return;
    setStatus("rendering");
    setVideoUrl(null);
    setVideo3dUrl(null);
    setActiveVideo("3b");
    setReport(null);
    setError(null);
    try {
      const response = await fetch(`${API_BASE}/api/render/${jobId}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sahne: scene }),
      });
      if (!response.ok) throw await getErrorMessage(response, "Video üretimi başlatılamadı.");
    } catch (renderError) {
      setError(renderError.message);
      setStatus("failed");
    }
  };

  const pointFromEvent = (event) => {
    const bounds = event.currentTarget.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(imageSize.width, ((event.clientX - bounds.left) / bounds.width) * imageSize.width)),
      y: Math.max(0, Math.min(imageSize.height, ((event.clientY - bounds.top) / bounds.height) * imageSize.height)),
    };
  };

  const handleMaskPointerDown = (event) => {
    if (!drawingMask) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    maskGesture.current = false;
    drawStart.current = pointFromEvent(event);
    setDragBox(null);
  };

  const handleMaskPointerMove = (event) => {
    if (!drawingMask || !drawStart.current) return;
    const point = pointFromEvent(event);
    setDragBox([drawStart.current.x, drawStart.current.y, point.x, point.y]);
  };

  const handleMaskPointerUp = (event) => {
    if (!drawingMask || !drawStart.current) return;
    const point = pointFromEvent(event);
    const start = drawStart.current;
    const box = [Math.min(start.x, point.x), Math.min(start.y, point.y), Math.max(start.x, point.x), Math.max(start.y, point.y)].map(Math.round);
    if (box[2] - box[0] > 4 && box[3] - box[1] > 4) {
      maskGesture.current = true;
      setManualMasks((current) => [...current, box]);
    }
    drawStart.current = null;
    setDragBox(null);
  };

  const handleMaskPointerCancel = () => {
    drawStart.current = null;
    maskGesture.current = false;
    setDragBox(null);
  };

  const renderIntake = () => {
    if (intakeMode === "manual") {
      return (
        <form className="manual-form" ref={manualFormRef} onSubmit={handleManualSubmit}>
          <SubStepper steps={manualSteps} current={manualStep} onGo={goToStep} />

          <div className="manual-layout">
            <LiveSketch scene={manualScene} step={manualStep} />
            <div className="manual-main">
              {manualStep === 0 && (
                <div className="manual-step-content" key="step-roads">
                  <SceneRoadsForm scene={manualScene} onChange={setManualScene} />
                  <div className="form-actions"><span>Adım 1 / 2</span><button type="button" className="button button-primary" onClick={() => goToStep(1)}>Araç bilgilerine geç <span aria-hidden="true">→</span></button></div>
                </div>
              )}

              {manualStep === 1 && (
                <div className="manual-step-content" key="step-vehicles">
                  <SceneVehiclesForm scene={manualScene} onChange={setManualScene} />
                  <div className="privacy-note"><span className="note-icon">i</span><p>Yalnızca rekonstrüksiyon için gerekli bilgileri girin. İsim, telefon, kimlik numarası veya plaka gibi kişisel verileri eklemeyin.</p></div>
                  <div className="form-actions"><button type="button" className="button button-secondary" onClick={() => goToStep(0)}><span aria-hidden="true">←</span> Geri</button><button type="submit" className="button button-primary" disabled={status === "analyzing"}>{status === "analyzing" ? "Sahne hazırlanıyor..." : <>Sahneyi incelemeye gönder <span aria-hidden="true">→</span></>}</button></div>
                </div>
              )}
            </div>
          </div>
        </form>
      );
    }

    return (
      <div className="upload-flow">
        <label
          className={`drop-zone ${file ? "has-file" : ""}`}
          onDragOver={(event) => event.preventDefault()}
          onDrop={(event) => {
            event.preventDefault();
            handleSelectedFile(event.dataTransfer.files?.[0]);
          }}
        >
          <input type="file" accept="image/*" onChange={handleFileChange} />
          <span className="upload-symbol" aria-hidden="true">↑</span>
          <strong>{file ? file.name : "Tutanak görselini buraya bırakın"}</strong>
          <span>{file ? "Başka bir görsel seçmek için tıklayın" : "veya dosya seçmek için tıklayın"}</span>
          <small>JPG, PNG veya WEBP · En fazla 15 MB</small>
        </label>

        {file && !imageSize && (
          <button type="button" className="button button-primary full-button" onClick={handleInspect} disabled={status === "inspecting"}>
            {status === "inspecting" ? "Görsel yerel olarak inceleniyor..." : "Hassas alanları tara"}
          </button>
        )}

        {file && imageSize && (
          <div className="privacy-review">
            <div className="privacy-note">
              <span className="note-icon">i</span>
              <p>Görsel önce bu sunucuda yerel OCR ile taranır. Harici analize geçmeden önce seçtiğiniz alanlar karartılır. Otomatik tespit her veriyi bulamayabilir; tutanağın tamamını kontrol edin ve eksik alanları kendiniz işaretleyin.</p>
            </div>
            <div
              ref={zoomTriggerRef}
              className="document-frame"
              role="button"
              tabIndex={0}
              aria-label="Tutanak önizlemesini büyüt"
              aria-haspopup="dialog"
              onClick={() => {
                if (maskGesture.current) {
                  maskGesture.current = false;
                  return;
                }
                setZoomLevel(1);
                setZoomOpen(true);
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  setZoomLevel(1);
                  setZoomOpen(true);
                }
              }}
            >
              <img src={previewUrl} alt="Tutanak önizlemesi" />
              <svg
                className={`redaction-overlay ${drawingMask ? "mask-drawing" : ""}`}
                viewBox={`0 0 ${imageSize.width} ${imageSize.height}`}
                preserveAspectRatio="none"
                onPointerDown={handleMaskPointerDown}
                onPointerMove={handleMaskPointerMove}
                onPointerUp={handleMaskPointerUp}
                onPointerCancel={handleMaskPointerCancel}
                aria-label="Görselde maskeleme alanı seç"
              >
                {candidates.filter((candidate) => candidate.selected).flatMap((candidate) =>
                  getCandidateBoxes(candidate).map((box, boxIndex) => (
                    <rect key={`${candidate.id}-${boxIndex}`} x={box[0]} y={box[1]} width={box[2] - box[0]} height={box[3] - box[1]} className="redaction-box" />
                  )),
                )}
                {manualMasks.map((box, index) => <rect key={`manual-${index}`} x={box[0]} y={box[1]} width={box[2] - box[0]} height={box[3] - box[1]} className="redaction-box manual-redaction" />)}
                {dragBox && <rect x={Math.min(dragBox[0], dragBox[2])} y={Math.min(dragBox[1], dragBox[3])} width={Math.abs(dragBox[2] - dragBox[0])} height={Math.abs(dragBox[3] - dragBox[1])} className="redaction-box drawing-redaction" />}
              </svg>
            </div>
            <p className="zoom-hint">Daha yakından incelemek için tutanak görseline tıklayın.</p>
            <div className="candidate-heading">
              <div><strong>Maskeleme kontrolü</strong><span>{candidates.length} olası alan bulundu</span></div>
              <div className="candidate-actions">
                <button type="button" className="text-button" onClick={handleInspect} disabled={status === "inspecting"}>{status === "inspecting" ? "Tekrar taranıyor..." : "Yeniden tara"}</button>
                <button type="button" className={`text-button ${drawingMask ? "selected" : ""}`} onClick={() => setDrawingMask((current) => !current)}>{drawingMask ? "Alan seçimini bitir" : "+ Alanı kendim işaretle"}</button>
              </div>
            </div>
            {drawingMask && <p className="helper-text">Görsel üzerinde kişisel bilgi bulunan bölgeyi sürükleyerek seçin.</p>}
            <div className="candidate-list">
              {candidates.length ? candidates.map((candidate) => (
                <label className="candidate-row" key={candidate.id}>
                  <input type="checkbox" checked={candidate.selected} onChange={(event) => setCandidates((current) => current.map((item) => item.id === candidate.id ? { ...item, selected: event.target.checked } : item))} />
                  <span className="candidate-copy">
                    <strong>{candidate.field || candidate.category}</strong>
                    <small>{candidate.section || "Genel"}{candidate.confidence < 0.65 ? " · Konumu doğrulayın" : ""}</small>
                  </span>
                  <small>Maskeleme</small>
                </label>
              )) : <p className="empty-candidates">Otomatik bir eşleşme bulunmadı. Lütfen önizlemeyi dikkatle kontrol edip gerekirse alanları kendiniz işaretleyin.</p>}
            </div>
            {manualMasks.length > 0 && <button type="button" className="text-button remove-mask" onClick={() => setManualMasks([])}>Elle seçilen alanları temizle ({manualMasks.length})</button>}
            <label className="confirm-row">
              <input type="checkbox" checked={privacyConfirmed} onChange={(event) => setPrivacyConfirmed(event.target.checked)} />
              <span>Önizlemenin tamamını kontrol ettim; işaretli alanların maskelenmesini ve kalan içeriğin analiz için işlenmesini onaylıyorum.</span>
            </label>
            <button type="button" className="button button-primary full-button" onClick={handleReportAnalyze} disabled={!privacyConfirmed || status === "analyzing"}>
              {status === "analyzing" ? "Tutanak analiz ediliyor..." : "Maskelenmiş tutanağı analiz et"}
            </button>
          </div>
        )}
      </div>
    );
  };

  const statusLabels = {
    idle: "Yeni çalışma",
    inspecting: "Ön inceleme",
    analyzing: "Analiz ediliyor",
    analyzed: "İnceleme bekliyor",
    previewing: "Önizleme hazırlanıyor",
    rendering: "Video oluşturuluyor",
    completed: "Tamamlandı",
    failed: "İşlem tamamlanamadı",
  };
  const activeStep = status === "completed" || status === "rendering" ? 2 : jobId ? 1 : 0;
  const locked = status === "rendering" || status === "previewing";
  const topbarLabel = statusLabels[status];
  const videoTabs = [
    { id: "3b", label: "3D simülasyon", hint: "Kesin hareket", url: video3dUrl },
    { id: "kusbakisi", label: "Kuşbakışı", hint: "Kesin hesap", url: videoUrl },
  ];
  const currentTab = videoTabs.find((tab) => tab.id === activeVideo) || videoTabs.find((tab) => tab.url) || null;
  const currentVideoUrl = currentTab?.url || null;
  const downloadNames = { "3b": "3d_simulasyon", kusbakisi: "kusbakisi" };

  return (
    <div className={`app-shell ${sidebarCollapsed ? "sidebar-collapsed" : ""}`}>
      <aside className={`sidebar ${mobileMenuOpen ? "mobile-expanded" : ""}`}>
        <a className="brand" href="#" aria-label="KazaLab ana sayfa">
          <span className="brand-mark"><span /></span>
          <span><strong>KazaLab</strong><small>REKONSTRÜKSİYON STÜDYOSU</small></span>
        </a>
        <div className="sidebar-label">ÇALIŞMA ALANI</div>
        <button className="nav-item active" type="button" title="Yeni rekonstrüksiyon" onClick={startNewReconstruction}><span className="nav-icon">▦</span><span className="nav-text">Yeni rekonstrüksiyon</span></button>
        <div className="sidebar-foot">
          <span className="status-dot" />
          <span><strong>Güvenli çalışma alanı</strong><small>Analiziniz bu oturumda</small></span>
        </div>
      </aside>

      <main className={`main-content ${sidebarCollapsed ? "sidebar-is-collapsed" : ""}`}>
        <header className="topbar">
          <div className="menu-controls">
            <button
              type="button"
              className="menu-toggle desktop-menu-toggle"
              aria-label={sidebarCollapsed ? "Menüyü genişlet" : "Menüyü daralt"}
              aria-expanded={!sidebarCollapsed}
              onClick={() => setSidebarCollapsed((current) => !current)}
            >
              <span aria-hidden="true">☰</span>
            </button>
            <button
              type="button"
              className="menu-toggle mobile-menu-toggle"
              aria-label={mobileMenuOpen ? "Menüyü kapat" : "Menüyü aç"}
              aria-expanded={mobileMenuOpen}
              onClick={() => setMobileMenuOpen((current) => !current)}
            >
              <span aria-hidden="true">☰</span>
            </button>
          </div>
          <div className="breadcrumbs"><span>Çalışma alanı</span><span className="breadcrumb-divider">/</span><strong>Yeni rekonstrüksiyon</strong></div>
          <div className="topbar-status"><span className={`status-dot ${status === "failed" ? "status-dot-error" : ""}`} />{topbarLabel}</div>
        </header>

        <section className="page-intro">
          <div>
            <div className="eyebrow"><span className="eyebrow-line" />ADLİ KAZA ANALİZİ</div>
            <h1>Kaza rekonstrüksiyonu</h1>
            <p>Tutanak veya adım adım girdiğiniz bilgilerle olay akışını görselleştirin.</p>
          </div>
          <div className="stepper" aria-label="Rekonstrüksiyon aşamaları">
            {[["01", "Bilgileri girin"], ["02", "Senaryoyu inceleyin"], ["03", "Videoyu oluşturun"]].map(([number, label], index) => (
              <div className={`stepper-item ${index === activeStep ? "stepper-current" : ""} ${index < activeStep ? "stepper-complete" : ""}`} key={number}>
                <span className="stepper-number">{number}</span><span>{label}</span>{index < 2 && <span className="stepper-line" />}
              </div>
            ))}
          </div>
        </section>

        {error && <div className="alert-error" role="alert"><strong>Bir sorun oluştu</strong><span>{error}</span><button type="button" onClick={() => setError(null)} aria-label="Hata mesajını kapat">×</button></div>}

        <div className={`workspace-grid ${jobId ? "review-workspace" : "step-one-focus"}`}>
          <section className="panel input-panel">
            <div className="panel-heading">
              <div><span className="section-kicker">{jobId ? "ADIM 02" : "ADIM 01"}</span><h2>{jobId ? "Sahne incelemesi" : "Kaza bilgileri"}</h2><p>{jobId ? "Krokiden okunan sahneyi kontrol edin, gerekirse düzeltin." : "Başlamak için bir bilgi giriş yöntemi seçin."}</p></div>
              <span className="panel-number">{jobId ? "02" : "01"}</span>
            </div>
            {!jobId && (
              <>
                <div className="mode-tabs" role="tablist" aria-label="Bilgi giriş yöntemi">
                  <button type="button" role="tab" aria-selected={intakeMode === "report"} className={intakeMode === "report" ? "mode-tab active" : "mode-tab"} onClick={() => { setIntakeMode("report"); setError(null); }}>
                    <span className="mode-icon">▤</span><span><strong>Tutanak yükle</strong><small>Görselden analiz et</small></span>
                  </button>
                  <button type="button" role="tab" aria-selected={intakeMode === "manual"} className={intakeMode === "manual" ? "mode-tab active" : "mode-tab"} onClick={() => { setIntakeMode("manual"); setError(null); }}>
                    <span className="mode-icon">☷</span><span><strong>Adım adım gir</strong><small>Bilgileri kendin doldur</small></span>
                  </button>
                </div>
                {renderIntake()}
              </>
            )}

            {jobId && scene && (
              <div className="review-content">
                <div className="success-banner"><span>✓</span><div><strong>Sahne hazır</strong><small>{analysisModel ? `Kroki ${analysisModel} ile okundu. ` : ""}Sağdaki önizlemeyi orijinal krokiyle karşılaştırın.</small></div></div>
                {scene.kroki_gozlemi && (
                  <div className="scene-note"><strong>Yapay zekânın krokide gördükleri</strong><p>{scene.kroki_gozlemi}</p></div>
                )}
                <SceneRoadsForm scene={scene} onChange={updateScene} disabled={locked} />
                <SceneVehiclesForm scene={scene} onChange={updateScene} disabled={locked} />
                <details className="data-details">
                  <summary>Sahne verisini (JSON) görüntüle</summary>
                  <pre className="json-box">{JSON.stringify(scene, null, 2)}</pre>
                </details>
                {previewStale && <p className="helper-text">Sahneyi değiştirdiniz. Önizlemeyi güncelleyip krokiyle tekrar karşılaştırın.</p>}
                <div className="button-row">
                  <button type="button" className="button button-secondary" onClick={handlePreview} disabled={locked}>
                    {status === "previewing" ? "Hazırlanıyor..." : "Önizlemeyi güncelle"}
                  </button>
                  <button type="button" className="button button-primary" onClick={handleRender} disabled={locked}>
                    {status === "rendering" ? "Video oluşturuluyor..." : "Onayla ve videoyu oluştur"}
                  </button>
                </div>
                <button type="button" className="text-button start-over" onClick={startNewReconstruction}>Yeni rekonstrüksiyon başlat</button>
              </div>
            )}
          </section>

          {jobId && <section className="panel output-panel">
            <div className="panel-heading">
              <div><span className="section-kicker">ADIM 03</span><h2>Simülasyon çıktısı</h2><p>{videoUrl ? "Aynı hesaplanmış hareketin iki görünümü." : "Önizlemeyi krokiyle karşılaştırın, ardından videoyu oluşturun."}</p></div>
              <span className="output-indicator"><span className={`status-dot ${status === "completed" ? "status-dot-success" : ""}`} />{status === "completed" ? "Hazır" : status === "rendering" ? "İşleniyor" : previewImage ? "Önizleme" : "Bekliyor"}</span>
            </div>
            {videoUrl && (
              <div className="video-tabs" role="tablist" aria-label="Video görünümü">
                {videoTabs.map((tab) => (
                  <button key={tab.id} type="button" role="tab" aria-selected={currentTab?.id === tab.id} className={`video-tab ${currentTab?.id === tab.id ? "active" : ""}`} onClick={() => setActiveVideo(tab.id)}>
                    <strong>{tab.label}</strong>
                    <small>{tab.hint}</small>
                  </button>
                ))}
              </div>
            )}
            <div className={`video-stage ${currentVideoUrl || (previewImage && status !== "rendering" && !videoUrl) ? "has-video" : ""}`}>
              {currentVideoUrl ? <video key={currentVideoUrl} src={currentVideoUrl} controls autoPlay loop muted playsInline /> : status === "rendering" ? (
                <div className="render-state"><div className="spinner" /><strong>Videolar kodla oluşturuluyor</strong><p>Kuşbakışı ve 3D simülasyon genellikle 20–60 saniye sürer. Bu sayfayı açık tutabilirsiniz.</p><small>İşlem kodu · {jobId}</small></div>
              ) : previewImage ? (
                <img className="preview-image" src={previewImage} alt="Sahne önizlemesi: araçların başlangıç konumu ve izleyecekleri yol" />
              ) : (
                <div className="empty-video">
                  <div className="scene-illustration" aria-hidden="true">
                    <span className="road-line road-line-one" /><span className="road-line road-line-two" /><span className="car-shape car-one" /><span className="car-shape car-two" /><span className="impact-dot" />
                  </div>
                  <strong>Simülasyonunuz burada görünecek</strong>
                  <p>Önce kaza bilgilerini girin, ardından sahneyi onaylayın.</p>
                </div>
              )}
            </div>
            {report && matchLabels[report.uyum] && (
              <div className={`match-banner match-${report.uyum}`}>
                <strong>{matchLabels[report.uyum][0]}</strong>
                <span>{matchLabels[report.uyum][1]}</span>
                <small>Hesaplanan ilk temas: A {contactLabel[report.hesaplanan_temas.A]}, B {contactLabel[report.hesaplanan_temas.B]} · Tutanak: A {contactLabel[report.tutanak_temas.A]}, B {contactLabel[report.tutanak_temas.B]}</small>
              </div>
            )}
            {currentVideoUrl && <a href={currentVideoUrl} download={`kaza_${downloadNames[currentTab.id]}_${jobId}.mp4`} className="button button-secondary download-button"><span aria-hidden="true">↓</span> {currentTab.label} videoyu indir <small>MP4</small></a>}
            <div className="output-footnote"><span className="note-icon">i</span><p>Video, tutanaktan okunan sahneden kodla hesaplanmış bir simülasyondur. Hızlar ve renkler temsilidir; resmi tespit veya bilirkişi raporu yerine geçmez.</p></div>
          </section>}
        </div>
        <footer className="page-footer"><span>KazaLab <span>·</span> Adli Trafik Rekonstrüksiyonu</span><span>Analiz çıktıları kullanıcı onayına tabidir</span></footer>
      </main>
      {zoomOpen && imageSize && (
        <div className="zoom-backdrop" role="dialog" aria-modal="true" aria-label="Büyütülmüş tutanak önizlemesi" onClick={(event) => event.target === event.currentTarget && setZoomOpen(false)}>
          <div className="zoom-toolbar">
            <div><strong>Tutanak önizlemesi</strong><small>{drawingMask ? "Maske eklemek için görsel üzerinde alanı sürükleyerek seçin." : "Maskeleme alanlarını büyütülmüş görünümde kontrol edin."}</small></div>
            <div className="zoom-actions">
              <button type="button" className={`zoom-mask-toggle ${drawingMask ? "active" : ""}`} aria-pressed={drawingMask} onClick={() => setDrawingMask((current) => !current)}>{drawingMask ? "Seçim açık" : "Alan işaretle"}</button>
              <button type="button" className="zoom-control" aria-label="Uzaklaştır" disabled={zoomLevel <= 1} onClick={() => setZoomLevel((level) => Math.max(1, level - 0.25))}>−</button>
              <span className="zoom-level" aria-live="polite">{Math.round(zoomLevel * 100)}%</span>
              <button type="button" className="zoom-control" aria-label="Yakınlaştır" disabled={zoomLevel >= 3} onClick={() => setZoomLevel((level) => Math.min(3, level + 0.25))}>+</button>
              <button type="button" className="zoom-control zoom-close" aria-label="Önizlemeyi kapat" ref={zoomCloseRef} onClick={() => setZoomOpen(false)}>×</button>
            </div>
          </div>
          <div className="zoom-scroll">
            <div className="zoom-document-space" style={{ width: `${zoomLevel * 100}%` }}>
              <div className="document-frame zoom-document-frame" style={{ aspectRatio: `${imageSize.width} / ${imageSize.height}` }}>
                <img src={previewUrl} alt="Büyütülmüş tutanak önizlemesi" />
                <svg
                  className={`redaction-overlay ${drawingMask ? "mask-drawing" : ""}`}
                  viewBox={`0 0 ${imageSize.width} ${imageSize.height}`}
                  preserveAspectRatio="none"
                  onPointerDown={handleMaskPointerDown}
                  onPointerMove={handleMaskPointerMove}
                  onPointerUp={handleMaskPointerUp}
                  onPointerCancel={handleMaskPointerCancel}
                  aria-label="Yakınlaştırılmış tutanak üzerinde maskeleme alanı seç"
                >
                  {candidates.filter((candidate) => candidate.selected).flatMap((candidate) =>
                    getCandidateBoxes(candidate).map((box, boxIndex) => (
                      <rect key={`${candidate.id}-${boxIndex}`} x={box[0]} y={box[1]} width={box[2] - box[0]} height={box[3] - box[1]} className="redaction-box" />
                    )),
                  )}
                  {manualMasks.map((box, index) => <rect key={`zoom-manual-${index}`} x={box[0]} y={box[1]} width={box[2] - box[0]} height={box[3] - box[1]} className="redaction-box manual-redaction" />)}
                  {dragBox && <rect x={Math.min(dragBox[0], dragBox[2])} y={Math.min(dragBox[1], dragBox[3])} width={Math.abs(dragBox[2] - dragBox[0])} height={Math.abs(dragBox[3] - dragBox[1])} className="redaction-box drawing-redaction" />}
                </svg>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
