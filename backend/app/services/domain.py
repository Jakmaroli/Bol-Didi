"""DOMAIN: everything that makes this "Bol Didi" rather than a generic voice form."""
import math
import re

from ..core.config import L


VACCINES = [
    "BCG", "OPV-0", "OPV-1", "OPV-2", "OPV-3",
    "Pentavalent-1", "Pentavalent-2", "Pentavalent-3",
    "Measles-1", "Measles-2", "Hepatitis B", "Vitamin A",
    "OPV", "Pentavalent", "Measles",   # bare names, when no dose number is said
]

KEYTERMS = [
    "BCG", "OPV", "Pentavalent", "Measles", "Hepatitis B", "Vitamin A", "ORS",
    "SAM", "MAM", "MUAC", "kilo", "gram", "centimetre", "height", "weight",
    "normal", "underweight", "anganwadi", "Poshan Tracker", "THR", "IFA",
    "dose", "booster", "teeka", "mahine", "vazan", "lambai",
]

FIELDS = ["mother_name", "child_name", "age_months", "weight_kg", "height_cm",
          "vaccines_done", "vaccines_pending", "nutrition_status"]
REQUIRED = ["child_name", "weight_kg"]
# Sanity ranges to catch misheard numbers (72 kilo for 7.2). Not official ICDS limits.
RANGES = {"age_months": (0, 72), "weight_kg": (1.0, 30.0), "height_cm": (40.0, 130.0)}

EXTRACT_PROMPT = f"""You extract one child-visit record from an anganwadi worker's spoken note.
The note may be in Hindi, Kannada, Tamil, Telugu, Marathi, Bengali or English, usually mixed
with English medical terms, and it may contain speech-recognition errors.

Return ONLY a JSON object with exactly these keys:
  "mother_name": string or null
  "child_name": string or null
  "age_months": integer or null        (years to months: "dedh saal" / "ಒಂದೂವರೆ ವರ್ಷ" = 18, "2 saal" = 24)
  "weight_kg": number or null          ("7 kilo 200 gram" = 7.2)
  "height_cm": number or null
  "vaccines_done": list of strings     (only from: {", ".join(VACCINES)})
  "vaccines_pending": list of strings  (same set)
  "nutrition_status": "Normal" | "MAM" | "SAM" | null   (ONLY if the worker says it)

Rules:
- Never guess. If something was not said, use null (or [] for the lists).
- Map vaccine names in any script to the fixed set: "बीसीजी", "ಬಿಸಿಜಿ", "பிசிஜி" -> "BCG";
  "पोलियो", "polio drops" -> "OPV"; "खसरा", "ದಡಾರ" -> "Measles".
- Given / done / ho gayi / ಆಗಿದೆ / போட்டாச்சு -> vaccines_done.
  Due / pending / baaki / ಬಾಕಿ / நிலுவை / మిగిలి -> vaccines_pending.
- Write names exactly as spoken, in the script the note uses.
- No explanation, no markdown, JSON only."""


def _num(v):
    return str(int(v)) if float(v).is_integer() else str(v)


def label(lang, field):
    return L(lang)["fields"][field]


def clean_name(raw) -> str | None:
    if not isinstance(raw, str):
        return None
    s = re.sub(r"[^\w\s.'\-̀-ͯऀ-෿฀-໿က-႟]", "", raw, flags=re.UNICODE)
    s = re.sub(r"\d+", "", s)
    s = " ".join(s.split())
    return s if any(ch.isalpha() for ch in s) else None


def clean_centre(raw) -> str | None:
    """A centre name is stored as the worker typed it (just trimmed and length-capped):
    commas, digits and the like are kept so it reads right on the register. Matching one
    centre to another is done on centre_key(), which ignores case, spaces and punctuation."""
    if not isinstance(raw, str):
        return None
    s = " ".join(raw.split())[:80]
    return s if any(ch.isalpha() for ch in s) else None


def centre_key(c):
    s = re.sub(r"[^\w\s\u0300-\u036f\u0900-\u0dff\u0e00-\u0eff\u1000-\u109f]|[\d_]", "", str(c or "").lower(), flags=re.UNICODE)
    return " ".join(s.split())


def normalise(rec: dict) -> dict:
    """Force the LLM output into the schema; drop anything outside it."""
    _vac_lower = {v.lower(): v for v in VACCINES}
    _vac_alias = {"polio": "OPV", "khasra": "Measles", "penta": "Pentavalent",
                  "measles1": "Measles-1", "measles2": "Measles-2",
                  "pentavalent1": "Pentavalent-1", "pentavalent2": "Pentavalent-2", "pentavalent3": "Pentavalent-3",
                  "opv0": "OPV-0", "opv1": "OPV-1", "opv2": "OPV-2", "opv3": "OPV-3"}
    _nutr_lower = {x.lower(): x for x in ("Normal", "MAM", "SAM")}

    def _safe_num(v):
        try:
            f = float(v)
            if math.isnan(f) or math.isinf(f):
                return None
            return f
        except (TypeError, ValueError):
            return None

    def _norm_vac(lst):
        out = []
        if isinstance(lst, (int, float)):  # a number or true: JSON's only values that can't be looped over
            lst = []
        for x in (lst or []):
            if not isinstance(x, str):
                continue
            key = x.strip().lower().replace("-", "").replace(" ", "")
            if x.strip() in VACCINES:
                out.append(x.strip())
            elif x.strip().lower() in _vac_lower:
                out.append(_vac_lower[x.strip().lower()])
            elif key in _vac_alias:
                out.append(_vac_alias[key])
        return out

    out = {}
    for f in FIELDS:
        v = rec.get(f)
        if f in ("vaccines_done", "vaccines_pending"):
            v = _norm_vac(v)
        elif f == "age_months":
            n = _safe_num(v)
            v = int(n) if n is not None and isinstance(v, (int, float)) and not isinstance(v, bool) else (int(n) if n is not None else None)
        elif f in ("weight_kg", "height_cm"):
            n = _safe_num(v)
            v = round(n, 1) if n is not None else None
        elif f == "nutrition_status":
            v = _nutr_lower.get(str(v).strip().lower()) if isinstance(v, str) else None
        else:
            v = clean_name(v) if isinstance(v, str) else None
        out[f] = v
    out["vaccines_pending"] = [x for x in out["vaccines_pending"] if x not in out["vaccines_done"]]
    return out


def validate(rec: dict, lang: str) -> list:
    """Problems as [{'field', 'kind': 'missing'|'range', 'say'}], worded in the worker's language."""
    s, issues = L(lang)["say"], []
    for f in REQUIRED:
        if rec.get(f) in (None, ""):
            issues.append({"field": f, "kind": "missing", "say": s["missing"].format(f=label(lang, f))})
    for f, (lo, hi) in RANGES.items():
        v = rec.get(f)
        if v is not None and not (lo <= v <= hi):
            issues.append({"field": f, "kind": "range", "say": s["range"].format(f=label(lang, f), v=_num(v))})
    return issues


def readback(rec: dict, lang: str) -> str:
    """The sentence the phone speaks back, in the worker's language."""
    s, u = L(lang)["say"], L(lang)["units"]
    parts = []
    c, m = rec["child_name"], rec["mother_name"]
    if c and m:
        parts.append(s["child_mother"].format(c=c, m=m))
    elif c:
        parts.append(c)
    if rec["age_months"] is not None:
        parts.append(f"{rec['age_months']} {u['months']}")
    if rec["weight_kg"] is not None:
        parts.append(f"{_num(rec['weight_kg'])} {u['kg']}")
    if rec["height_cm"] is not None:
        parts.append(f"{_num(rec['height_cm'])} {u['cm_long']}")
    out = ", ".join(parts) + s["stop"]
    joiner = f" {s['and']} "
    if rec["vaccines_done"]:
        out += " " + s["done"].format(list=joiner.join(rec["vaccines_done"]))
    if rec["vaccines_pending"]:
        out += " " + s["pending"].format(list=joiner.join(rec["vaccines_pending"]))
    if rec["nutrition_status"]:
        out += " " + s["nutrition"].format(x=rec["nutrition_status"])
    return out + " " + s["question"]


# Demo mode (no API key): each worker's recordings cycle through three visits in her language:
# a complete one, one with the weight missing, one with a misheard weight. "truth" is what
# re-speaking the field returns. Languages with one sample get the other two generated.
def samples_for(lang):
    s = L(lang)["samples"]
    if len(s) >= 3:
        return s
    base = s[0]
    w, wt = base["record"]["weight_kg"], base.get("weight_text", "")
    wrong = round(w * 10)
    return [
        base,
        {"transcript": base["transcript"].replace(", " + wt, ""),
         "record": {**base["record"], "weight_kg": None}, "truth": {"weight_kg": w}},
        {"transcript": base["transcript"].replace(wt, wt.replace(_num(w), str(wrong), 1)),
         "record": {**base["record"], "weight_kg": wrong}, "truth": {"weight_kg": w}},
    ]


_mock_n: dict = {}        # (user id, language) -> how many demo recordings so far
_mock_by_visit: dict = {}  # visit id -> the demo sample it came from


def mock_next(user_id, lang):
    smp = samples_for(lang)
    n = _mock_n.get((user_id, lang), 0)
    _mock_n[(user_id, lang)] = n + 1
    return smp[n % len(smp)]
