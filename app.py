"""Yashashri Logistic - Voice LR (SSG Softech Solution) - bolkar Transport LR (Bilty) bharein.
Mic -> Whisper (Hindi) -> Claude (fields) -> editable form -> SQLite -> PDF."""
import io, json, re, sqlite3, difflib, datetime as dt
import pandas as pd
import re
import streamlit as st
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas

st.set_page_config(page_title="Yashashri Logistic - Voice LR", page_icon="🚚", layout="centered")
try:
    S = dict(st.secrets)
except Exception:
    S = {}
import os
SB_TABLE = re.sub(r"[^A-Za-z0-9_]", "", str(S.get("SUPABASE_TABLE", "lr_yashashri"))) or "lr_yashashri"   # har company ki alag table
PW_ROW = "__APP_PASSWORD__"   # Supabase mein password ka hash isi naam ki row mein (LR list mein nahi dikhti)
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lr.db")

# ---------- database ----------
def db():
    c = sqlite3.connect(DB)
    c.execute("create table if not exists parties(name text primary key)")
    c.execute("create table if not exists settings(k text primary key, v text)")
    c.execute("""create table if not exists lr(id integer primary key autoincrement,
        lr_no text, date text, consignor text, consignee text, frm text, to_ text,
        truck text, packages text, packing text, descr text, weight text, cweight text,
        ftype text, freight text, advance text, created text)""")
    have = [r[1] for r in c.execute("pragma table_info(lr)")]
    for col in ("rate", "stch", "gench", "value", "invoice", "items", "data", "updated"):
        if col not in have:
            c.execute(f"alter table lr add column {col} text")
    return c

def parties():
    with db() as c:
        return [r[0] for r in c.execute("select name from parties order by name")]

# Yashashri Logistic ki details - unki LR copy (No. 11291) se. Company Details tab ya secrets.toml se badal sakte hain.
DEFAULTS = {
    "COMPANY_NAME": "YASHASHRI LOGISTIC",
    "COMPANY_ADDRESS": "GAT NO 106, NEAR ARIHANT SERVICE CENTER, BYE PASS ROAD\nSAMBHAJIPUR , JAYSINGPUR",
    "EMAIL": "m4hadpad@gmail.com",
    "MOBILES": "7875669392",
    "GSTIN": "27ACLPH4348F1ZK",
    "TRANSPORTER_ID": "m4hadpad@gmail.com",
    "BANK_HOLDER": "YASHASHRI LOGISTIC",
    "BANK_NAME": "ICICI BANK",
    "BANK_AC": "637705001654",
    "BANK_IFSC": "ICIC0006377",
    "TERMS": "BOOKED AT OWNERS RISK\nGOODS TO BE INSURED BY THE PARTY AND TO BE SENT AT OWNERS RISK\n"
             "WE ARE NOT RESPONSIBILE FOR BREAKAGE LEAKAGE AND DAMAGE\nSUBJECT TO JAYSINGPUR JURISDICTION ONLY\n"
             "PLEASE READ THE DEATAILEDTERMS AND CONDITIONS SHOWN OVERLEAF",
    "LR_PREFIX": "",
    "LR_START": "11292",
    "BILL_PREFIX": "YL/26-27/",
}
# Inhe khaali karke Save karein to khaali hi rahenge (default wapas nahi aayega)
CAN_BLANK = {"MOBILES", "EMAIL", "GSTIN", "TRANSPORTER_ID", "TERMS", "BANK_HOLDER", "BANK_NAME", "BANK_BRANCH", "BANK_IFSC", "BANK_AC", "LR_PREFIX", "BILL_PREFIX", "WA_TO"}
CFG_KEY = "__COMPANY__"

@st.cache_data(ttl=60, show_spinner=False)
def _cloud_cfg():
    """Online: Company Details Supabase mein, taaki app restart hone par na mitein."""
    return json.loads(_sb_get(CFG_KEY) or "{}")

def cfg(key, default=""):
    """Pehle app ki Company Details (online: Supabase, laptop: lr.db), phir secrets.toml, phir Yashashri ki default details."""
    v = None
    if _sb():
        try:
            v = _cloud_cfg().get(key)
        except Exception:
            pass
    if v is None:
        with db() as c:
            r = c.execute("select v from settings where k=?", (key,)).fetchone()
        v = r[0] if r else None
    if v == "" and key in CAN_BLANK:
        return ""
    return v if v not in (None, "") else str(S.get(key, DEFAULTS.get(key, default)))

def cfg_save(vals):
    vals = {k: str(v or "").strip() for k, v in vals.items()}
    with db() as c:
        for k, v in vals.items():
            c.execute("insert or replace into settings values(?,?)", (k, v))
    if _sb():
        try:
            old = json.loads(_sb_get(CFG_KEY) or "{}")
        finally:
            _cloud_cfg.clear()
        old.update(vals); _sb_put(CFG_KEY, json.dumps(old, ensure_ascii=False)); _cloud_cfg.clear()

def app_url():
    """QR ke liye app ka online link: Company Details / Secrets mein diya hua, warna Streamlit Cloud par apne aap."""
    v = str(cfg("APP_URL")).strip().rstrip("/")
    if v:
        return v if v.startswith("http") else "https://" + v
    try:
        from urllib.parse import urlsplit
        u = urlsplit(str(st.context.url or ""))
        if (u.hostname or "").endswith(".streamlit.app"):
            return f"https://{u.hostname}"
    except Exception:
        pass
    return ""

# ---------- LR storage (laptop: SQLite file | online: Supabase, taaki restart par LR na mitein) ----------
def _sb():
    u, k = str(S.get("SUPABASE_URL", "")).strip().rstrip("/"), str(S.get("SUPABASE_KEY", "")).strip()
    if not (u and k):
        return None
    h = {"apikey": k, "Content-Type": "application/json"}
    if not k.startswith("sb_"):   # purani (JWT) keys ko Authorization bhi chahiye; naye sb_secret_/sb_publishable_ keys ko nahi
        h["Authorization"] = "Bearer " + k
    return u, h

def storage_mode():
    return "Supabase (online, surakshit)" if _sb() else "Is computer ki file (lr.db)"

def _chk(r):
    if r.status_code >= 400:
        raise RuntimeError(f"Supabase {r.status_code}: {r.text[:300]}")

def _sb_get(key):
    """Supabase ki ek khaas row (company details, photo) - LR list mein nahi dikhti."""
    import requests
    u, h = _sb()
    r = requests.get(u + f"/rest/v1/{SB_TABLE}?select=data&lr_no=eq.{key}", headers=h, timeout=20)
    _chk(r)
    rows = r.json()
    return rows[0]["data"] if rows else ""

def _sb_put(key, val):
    import requests
    u, h = _sb()
    r = requests.post(u + f"/rest/v1/{SB_TABLE}?on_conflict=lr_no", headers=dict(h, Prefer="resolution=merge-duplicates"), timeout=30,
                      json={"lr_no": key, "data": val, "updated": "2000-01-01T00:00:00Z"})
    _chk(r)

def lr_pack(d):
    o = {k: d.get(k, "") for k in KEYS + ["date", "ftype", "wunit", "consignor_gst", "consignee_gst", "po_no", "runit"]}
    o["show_frt"] = bool(d.get("show_frt")); o["sign"] = bool(d.get("sign", True)); o["items"] = d.get("items") or []
    if d.get("bill"):
        o["bill"] = d["bill"]
    if d.get("billed_in"):   # ye LR kisi doosri LR ke bill mein juda hai
        o["billed_in"] = d["billed_in"]
    if d.get("no_lr"):       # bina LR ka bill (sirf invoice)
        o["no_lr"] = True
    return o

def _from_row(r):
    if r.get("data"):
        d = json.loads(r["data"])
    else:   # purane LR (jo naye format se pehle save hue)
        d = {k: r.get(k) or "" for k in KEYS + ["date", "ftype"]}
        d["frm"], d["to"] = r.get("frm") or "", r.get("to_") or ""
        d["items"] = json.loads(r["items"]) if r.get("items") else [{"packages": r.get("packages") or "", "packing": r.get("packing") or "", "descr": r.get("descr") or ""}]
        d["sign"] = True
    d.setdefault("wunit", "KG")
    for k in KEYS + ["date", "ftype"]:
        d.setdefault(k, "")
    d["packages"], d["packing"], d["descr"] = items_summary(d["items"])
    d["_updated"] = r.get("updated") or r.get("created") or ""
    return d

@st.cache_resource(show_spinner=False)
def _lr_cache():
    return {}

def _sb_rows(sb):
    """Supabase se SAARI rows. Supabase ek baar mein max 1000 row deta hai, isliye tukdon mein laate hain.
    Pehle chhota sa check (kitni row + aakhri save); kuch badla na ho to pichhli list hi use hoti hai."""
    import requests
    url = sb[0] + "/rest/v1/" + SB_TABLE
    h = dict(sb[1]); h["Prefer"] = "count=exact"
    r = requests.get(url + "?select=updated&order=updated.desc&limit=1", headers=h, timeout=20)
    _chk(r)
    total = int(r.headers["Content-Range"].split("/")[-1])
    top = r.json()
    last = str(top[0].get("updated") or "") if top else ""
    cache, key = _lr_cache(), (url, total, last)
    if cache.get("key") == key:
        return cache["rows"]
    rows, seen, off = [], set(), 0
    while True:
        r = requests.get(url + f"?select=lr_no,data,updated&order=updated.desc,lr_no.asc&limit=1000&offset={off}", headers=sb[1], timeout=30)
        _chk(r)
        part = r.json()
        for x in part:
            if x["lr_no"] not in seen:
                seen.add(x["lr_no"]); rows.append(x)
        off += len(part)
        if not part or off >= total:
            break
    try:   # abhi-abhi save hua ho to yaad mat rakho (usi second mein doosra save chhoot sakta hai)
        old = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(last.replace("Z", "+00:00"))).total_seconds() > 5
    except (ValueError, TypeError):
        old = False
    if old:
        cache.update(key=key, rows=rows)
    return rows

def _lr_all_raw():
    """Saare saved LR, sabse naya pehle."""
    sb = _sb()
    if sb:
        return [_from_row({"data": x["data"], "updated": x.get("updated")}) for x in _sb_rows(sb) if not str(x.get("lr_no", "")).startswith("__")]
    with db() as c:
        c.row_factory = sqlite3.Row
        rows = [dict(x) for x in c.execute("select * from lr order by coalesce(updated, created) desc, id desc")]
    return [_from_row(x) for x in rows]

NOLR_PRE = "BINA-LR-"   # bina LR wale bill ki andar ki entry (LR list / register mein nahi dikhti)

def is_nolr(x):
    return bool((x or {}).get("no_lr")) or str((x or {}).get("lr_no", "")).startswith(NOLR_PRE)

def lr_show(no):
    """Bill / PDF par LR number; bina LR wale bill mein khaali."""
    return "" if str(no or "").startswith(NOLR_PRE) else str(no or "")

def lr_all(with_nolr=False):
    """Saare saved LR, sabse naya pehle. with_nolr=True: bina LR wale bill bhi."""
    out = _lr_all_raw()
    return out if with_nolr else [x for x in out if not is_nolr(x)]

def _norm_no(no):
    return str(no or "").strip().upper()

def lr_exists(no):
    n = _norm_no(no)
    return bool(n) and any(_norm_no(x["lr_no"]) == n for x in lr_all(True))

@st.cache_data(ttl=60, show_spinner=False)
def lr_numbers():
    """Live duplicate warning ke liye saved LR numbers (1 min cache, save par turant refresh)."""
    try:
        return {_norm_no(x["lr_no"]) for x in lr_all()}
    except Exception:
        return set()

def lr_get(no):
    """Ek saved LR (ya None)."""
    n = _norm_no(no)
    try:
        return next((x for x in lr_all(True) if _norm_no(x["lr_no"]) == n), None)
    except Exception:
        return None

def lr_save(d):
    """Naya LR jodta hai ya wahi LR number ho to usi ko update karta hai."""
    if "bill" not in d or "billed_in" not in d:   # LR edit karne par uska bill / bill ka link na mite
        old = lr_get(d.get("lr_no")) or {}
        d = dict(d)
        if "bill" not in d and old.get("bill"):
            d["bill"] = old["bill"]
        if "billed_in" not in d and old.get("billed_in"):
            d["billed_in"] = old["billed_in"]
    data = json.dumps(lr_pack(d), ensure_ascii=False)
    now = dt.datetime.now().isoformat(timespec="seconds")
    with db() as c:
        for p in (d["consignor"], d["consignee"]):
            c.execute("insert or ignore into parties values(?)", (p,))
    sb = _sb()
    if sb:
        import requests
        h = dict(sb[1]); h["Prefer"] = "resolution=merge-duplicates"
        r = requests.post(sb[0] + "/rest/v1/" + SB_TABLE + "?on_conflict=lr_no", headers=h, timeout=20,
                          json={"lr_no": d["lr_no"], "data": data, "updated": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z"})
        _chk(r)
        lr_numbers.clear()
        party_names.clear(); place_names.clear()
        remember_gst(d)
        return
    cols = ["lr_no", "date", "consignor", "consignee", "frm", "to_", "truck", "packages", "packing", "descr",
            "weight", "cweight", "ftype", "freight", "advance", "value", "invoice"]
    vals = [wtxt(d, "weight") if c_ == "weight" else wtxt(d, "cweight") if c_ == "cweight" else d.get("to" if c_ == "to_" else c_, "") for c_ in cols]
    vals += [json.dumps(d.get("items") or [], ensure_ascii=False), data, now]
    with db() as c:
        row = c.execute("select id from lr where lr_no=?", (d["lr_no"],)).fetchone()
        if row:
            c.execute("update lr set " + ",".join(f"{x}=?" for x in cols + ["items", "data", "updated"]) + " where id=?", vals + [row[0]])
        else:
            c.execute(f"insert into lr({','.join(cols)},items,data,updated,created) values({','.join('?' * (len(cols) + 4))})", vals + [now])
    lr_numbers.clear()
    party_names.clear(); place_names.clear()
    remember_gst(d)

def next_lr_no():
    pre = cfg("LR_PREFIX")
    try:
        start = int(cfg("LR_START", "1") or 1)
    except ValueError:
        start = 1
    try:
        nums = [int(m.group(1)) for x in lr_all() if x["lr_no"].startswith(pre) and (m := re.search(r"(\d+)$", x["lr_no"]))]
    except Exception:
        nums = []
    return f"{pre}{max(nums + [start - 1]) + 1}"

def match_party(name):
    if not name:
        return name
    p = party_names()
    low = {x.lower(): x for x in p}
    m = difflib.get_close_matches(name.lower(), list(low), n=1, cutoff=0.75)
    return low[m[0]] if m else name

# ---------- voice + AI ----------
# Model band ho jaaye (404) to agle model par apne aap chala jaata hai
GEM_MODELS = [m for m in [S.get("GEMINI_MODEL"), "gemini-3.5-flash-lite", "gemini-flash-latest"] if m]

@st.cache_resource
def _gem():
    # client ko cache mein sambhal ke rakhte hain, warna request ke beech band ho jaata hai
    from google import genai
    return genai.Client(api_key=S["GEMINI_API_KEY"])

def _gen(**kw):
    last = None
    for m in GEM_MODELS:
        try:
            return _gem().models.generate_content(model=m, **kw)
        except Exception as e:
            last = e
            if "404" in str(e) or "NOT_FOUND" in str(e):
                continue
            raise
    raise last

def transcribe(audio_bytes, mime="audio/wav", name="voice.wav"):
    if S.get("GEMINI_API_KEY"):
        from google.genai import types
        r = _gen(contents=[
            "Transcribe this Hindi/Hinglish/Marathi transport LR dictation exactly. "
            "Write names in English letters, numbers as digits. Return only the text.",
            types.Part.from_bytes(data=audio_bytes, mime_type=mime)])
        return r.text.strip()
    from openai import OpenAI
    cl = OpenAI(api_key=S["OPENAI_API_KEY"])
    r = cl.audio.transcriptions.create(
        model="whisper-1", file=(name, audio_bytes), language="hi",
        prompt="Transport LR bilty: from, to, consignor, consignee, packages, wooden box, "
               "weight kg, freight, TBB, To Pay, Paid, truck number, truck type, driver name, driver mobile, e-way bill, hamali, advance")
    return r.text

PROMPT = """Extract transport LR (consignment note) fields from the spoken text (Hindi/Hinglish/Marathi/English).
Return ONLY a JSON object with these keys; use "" if not said, never guess:
lr_no, date (YYYY-MM-DD or ""), consignor, consignee, frm, to, truck (uppercase, no spaces, e.g. MH09CA9713), truck_type (e.g. 16 MT TRUCK, 20 ft container), driver (driver name), driver_mob (driver mobile number, digits only),
consignor_addr, consignee_addr (address of each party without the party name, only if said),
items (LIST, one entry per different goods/item mentioned; each entry is an object with: packages (number), packing (e.g. wooden box, bori, drum), descr (goods name); example: "2 wooden box copper rod aur 5 bori chawal" gives two entries), weight (actual weight, number exactly as said, do NOT convert), wunit (unit of actual weight: "KG", "MT" (ton/tonne/metric ton) or "Fixed" if the weight is said to be fixed; "" if not said), rate (freight rate in rupees, number), runit (what the rate is per: "MT", "KG" or "FIXED"; "" if not said),
ftype (payment mode: one of TBB, To Pay, Paid, or ""), freight (rupees number), advance (rupees number), value (INVOICE AMOUNT = value of the goods as said, amount or text), invoice (PARTY INVOICE / CHALLAN NUMBER as text, exactly as said, e.g. 30215; several separated by comma),
ocharge (other charges like hamali, loading, unloading, detention, toll: text with ONE charge per line as "NAME AMOUNT", e.g. "HAMALI 500\\nDETENTION 1000"; "" if none; NOT the freight or advance),
ewaybill (E-Way Bill number, digits only), consignor_gst and consignee_gst (15-character GSTIN of each party, if said), po_no (purchase order number).
If a weight has no unit said, leave its unit "". Write names in English letters. Text: """

def extract(text):
    if S.get("GEMINI_API_KEY"):
        from google.genai import types
        r = _gen(contents=PROMPT + text,
            config=types.GenerateContentConfig(response_mime_type="application/json"))
        raw = r.text
    else:
        import anthropic
        cl = anthropic.Anthropic(api_key=S["ANTHROPIC_API_KEY"])
        m = cl.messages.create(model=S.get("CLAUDE_MODEL", "claude-haiku-5-5"), max_tokens=1200,
                               messages=[{"role": "user", "content": PROMPT + text}])
        raw = m.content[0].text
    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    return json.loads(raw)

# ---------- Party GST (ek baar daala to yaad rehta hai) ----------
GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")

def _pkey(name):
    return re.sub(r"\s+", " ", str(name or "")).strip().upper()

def gst_master():
    """{PARTY NAAM: GSTIN} - bill wali party list se."""
    try:
        return {k: v.get("gstin", "") for k, v in bill_parties().items() if v.get("gstin")}
    except Exception:
        return {}

def remember_gst(d):
    """LR save hone par Consignor/Consignee ka GSTIN aur address party list mein yaad rakho."""
    try:
        p = bill_parties(); changed = False
        for who in ("consignor", "consignee"):
            nm, g = str(d.get(who, "") or "").strip(), str(d.get(who + "_gst", "") or "").strip().upper()
            ad = str(d.get(who + "_addr", "") or "").strip()
            if not nm or not (g or ad):
                continue
            rec = p.get(_pkey(nm), {"name": nm, "addr": "", "tax": "NONE"})
            if g and rec.get("gstin") != g:
                rec["gstin"] = g
                code = state_of(g)[0]
                if code in GST_STATES:
                    rec["state"] = code
                p[_pkey(nm)] = rec; changed = True
            if ad and rec.get("addr") != ad:
                rec["addr"] = ad; p[_pkey(nm)] = rec; changed = True
        if changed:
            kv_set(PARTY_KEY, json.dumps(p, ensure_ascii=False)); party_names.clear(); place_names.clear()
    except Exception:
        pass   # yaad na rahe to bhi LR save ho jaana chahiye

def _party_gst_cb(who):
    """Consignor/Consignee ka naam badla to uska saved GSTIN + address bhar do (na mile to khaali)."""
    ss = st.session_state
    p = bill_parties(); rec = p.get(_pkey(ss.get("f_" + who)), {})
    for k, fld in (("f_cnor_gst" if who == "consignor" else "f_cnee_gst", "gstin"), (f"f_{who}_addr", "addr")):
        cur = str(ss.get(k, "") or "").strip()
        if rec.get(fld):
            ss[k] = rec[fld]
        elif cur and cur in {str(v.get(fld) or "").strip() for v in p.values()}:   # pichhli (doosri) party ka tha - hatao; haath se daala naya rehne do
            ss[k] = ""

@st.cache_data(ttl=60, show_spinner=False)
def party_names():
    """Dropdown ke liye saved Consignor/Consignee naam: Parties list + purane LR + laptop ki list."""
    seen = {}
    def add(n):
        n = re.sub(r"\s+", " ", str(n or "")).strip()
        if n and _pkey(n) not in seen:
            seen[_pkey(n)] = n
    try:
        for v in bill_parties().values():
            add(v.get("name"))
    except Exception:
        pass
    try:
        for x in lr_all():
            add(x.get("consignor")); add(x.get("consignee"))
    except Exception:
        pass
    try:
        for n in parties():
            add(n)
    except Exception:
        pass
    return sorted(seen.values(), key=str.upper)

@st.cache_data(ttl=60, show_spinner=False)
def place_names():
    """From / To dropdown ke liye purane LR ki jagah ke naam."""
    seen = {}
    try:
        for x in lr_all():
            for n in (x.get("frm"), x.get("to")):
                n = re.sub(r"\s+", " ", str(n or "")).strip()
                if n and _pkey(n) not in seen:
                    seen[_pkey(n)] = n
    except Exception:
        pass
    return sorted(seen.values(), key=str.upper)

def _place_pick_cb(k):
    ss = st.session_state
    if ss.get("pick_" + k):
        ss["f_" + k] = ss["pick_" + k]

def _party_pick_cb(who):
    """Dropdown se party chuni to naam aur saved GSTIN form mein bhar do."""
    ss = st.session_state
    v = ss.get("pick_" + who)
    if v:
        ss["f_" + who] = v
        _party_gst_cb(who)

def _gst_upper_cb(k):
    st.session_state[k] = re.sub(r"\s+", "", str(st.session_state.get(k, ""))).upper()

# ---------- LR copies: 1 ya 4 (user ki choice, yaad rehti hai) ----------
def lr_all_copies():
    return [x.strip().upper() for x in str(cfg("LR_COPIES", "CONSIGNEE COPY,CONSIGNOR COPY,DRIVER COPY,TRANSPORTER COPY")).split(",") if x.strip()]

def lr_copy_mode():
    m = st.session_state.get("lr_ncopy") or cfg("LR_COPY_MODE", "all")
    return "1" if str(m) == "1" else "all"

def lr_copy_list():
    allc = lr_all_copies()
    return [""] if lr_copy_mode() == "1" or not allc else allc

def _ncopy_cb(wkey):
    v = st.session_state.get(wkey, "all")
    st.session_state["lr_ncopy"] = v
    try:
        with db() as c:
            c.execute("insert or replace into settings values('LR_COPY_MODE', ?)", (v,))
    except Exception:
        pass

def copy_choice(wkey):
    """LR PDF ki copies chunne ka option (Naya LR aur Saved LR dono jagah, ek hi choice)."""
    n = len(lr_all_copies()) or 1
    st.session_state[wkey] = lr_copy_mode()
    st.radio("LR PDF mein kitni copies?", ["1", "all"], key=wkey, horizontal=True, on_change=_ncopy_cb, args=(wkey,),
             format_func=lambda v: "1 copy" if v == "1" else f"{n} copies ({', '.join(x.title() for x in lr_all_copies())})")

# ---------- form state ----------
MAXI = 8   # ek LR mein max item lines
KEYS = ["lr_no", "consignor", "consignee", "consignor_addr", "consignee_addr", "frm", "to", "truck", "truck_type", "driver", "driver_mob",
        "weight", "freight", "advance", "value", "invoice", "rate", "ewaybill", "ocharge"]
CORE_KEYS = ["consignor", "consignee", "frm", "to", "truck", "driver", "weight", "invoice"]   # inke khaali hone par yaad dilao

def charge_list(text):
    """Other Charges ka text ('HAMALI 500' - har line ek charge) -> [(naam, rakam)]"""
    out = []
    for ln in str(text or "").split("\n"):
        ln = ln.strip()
        if not ln:
            continue
        m = re.search(r"(?:^|(?<=[\s:=.\-]))(\d[\d,]*(?:\.\d+)?)\s*(?:/-|rs\.?|rupees|rupaye)?\s*$", ln, re.I)
        nm = re.sub(r"[\s:=\-]*(?:rs\.?|₹)?[\s:=\-]*$", "", ln[:m.start()], flags=re.I) if m else ln
        out.append((nm.strip().upper() or "OTHER CHARGES", num(m.group(1)) if m else 0.0))
    return out

def lr_totals(d):
    """LR ka hisaab: Freight + Other Charges - Advance = Balance."""
    ol = charge_list(d.get("ocharge")); oc = round(sum(v for _, v in ol), 2); adv = num(d.get("advance"))
    gross = round(num(d.get("freight")) + oc, 2)
    return {"olist": ol, "oc": oc, "adv": adv, "gross": gross, "topay": round(gross - adv, 2)}

def _ftype_cb():
    """To Pay LR par rakam dikhni chahiye (driver ko leni hai); TBB / Paid par nahi."""
    st.session_state["f_show_frt"] = st.session_state.get("f_ftype") == "To Pay"

def init():
    for k in KEYS:
        st.session_state.setdefault("f_" + k, "")
    st.session_state.setdefault("n_items", 1)
    for i in range(MAXI):
        for p in ("ipk", "ipack", "idesc"):
            st.session_state.setdefault(f"f_{p}_{i}", "")
    st.session_state.setdefault("f_ftype", "TBB")
    st.session_state.setdefault("f_date", dt.date.today())
    st.session_state.setdefault("f_cnor_gst", ""); st.session_state.setdefault("f_cnee_gst", ""); st.session_state.setdefault("f_po", "")
    st.session_state.setdefault("f_runit", "MT")
    st.session_state.setdefault("f_show_frt", False); st.session_state.setdefault("f_sign", True)
    if not st.session_state["f_lr_no"]:
        st.session_state["f_lr_no"] = next_lr_no()

LABEL = {"lr_no": "LR No.", "consignor": "Consignor", "consignee": "Consignee", "consignor_addr": "Consignor Address", "consignee_addr": "Consignee Address",
         "frm": "From", "to": "To", "truck": "Truck No.", "truck_type": "Truck Type", "driver": "Driver Name", "driver_mob": "Driver Mobile",
         "weight": "Weight", "freight": "Freight Rs.", "advance": "Advance", "value": "Invoice Amount", "invoice": "Party Invoice/Challan No.",
         "rate": "Rate", "ewaybill": "E-way Bill", "ocharge": "Other Charges"}

def apply(d):
    """Sirf wahi fields bharta hai jo bole gaye; baaki jaise hain waise rehte hain."""
    filled = []
    for k in KEYS:
        v = str(d.get(k, "") or "").strip()
        if k in ("consignor", "consignee"):
            v = match_party(v)
        if v:
            st.session_state["f_" + k] = v
            filled.append(LABEL[k])
    items = d.get("items")
    if not isinstance(items, list):
        items = []
    if not items and any(d.get(x) for x in ("packages", "packing", "descr")):
        items = [{"packages": d.get("packages", ""), "packing": d.get("packing", ""), "descr": d.get("descr", "")}]
    items = [it for it in items if isinstance(it, dict) and any(str(it.get(x, "") or "").strip() for x in ("packages", "packing", "descr"))][:MAXI]
    if items:
        st.session_state["n_items"] = len(items)
        for i in range(MAXI):
            it = items[i] if i < len(items) else {}
            st.session_state[f"f_ipk_{i}"] = str(it.get("packages", "") or "").strip()
            st.session_state[f"f_ipack_{i}"] = str(it.get("packing", "") or "").strip()
            st.session_state[f"f_idesc_{i}"] = str(it.get("descr", "") or "").strip()
        filled.append(f"Items ({len(items)})")
    w = str(d.get("weight", "") or "").strip()
    u = str(d.get("wunit", "") or "").strip()
    if w or u:
        st.session_state["f_weight"] = parse_wt(f"{w} {u}")[0]
        if "Weight" not in filled:
            filled.append("Weight")
    if d.get("ftype") in ("TBB", "To Pay", "Paid"):
        st.session_state["f_ftype"] = d["ftype"]; _ftype_cb()
        filled.append("Freight type")
    try:
        if d.get("date"):
            st.session_state["f_date"] = dt.date.fromisoformat(d["date"])
    except ValueError:
        pass
    for who in ("consignor", "consignee"):
        if str(d.get(who, "") or "").strip():
            _party_gst_cb(who)
            if str(d.get(who + "_addr", "") or "").strip():   # naya address bola ho to wahi rahe
                st.session_state[f"f_{who}_addr"] = str(d[who + "_addr"]).strip()
    ss = st.session_state
    for k, fk in (("consignor_gst", "f_cnor_gst"), ("consignee_gst", "f_cnee_gst")):
        g = re.sub(r"[^0-9A-Z]", "", str(d.get(k, "") or "").upper())
        if g:
            ss[fk] = g; filled.append(k.split("_")[0].capitalize() + " GSTIN")
    if str(d.get("po_no", "") or "").strip():
        ss["f_po"] = str(d["po_no"]).strip(); filled.append("PO No.")
    if str(d.get("runit", "") or "").upper() in RATE_UNITS:
        ss["f_runit"] = str(d["runit"]).upper()
    if num(d.get("rate")) and not num(d.get("freight")):   # rate bola, freight nahi: apne aap nikaalo
        _lr_rate_cb()
    return filled

def num(x):
    try:
        return float(str(x).replace(",", "") or 0)
    except ValueError:
        return 0.0

def get_items(ss):
    out = []
    for i in range(int(ss.get("n_items", 1))):
        it = {"packages": str(ss.get(f"f_ipk_{i}", "")).strip(), "packing": str(ss.get(f"f_ipack_{i}", "")).strip(),
              "descr": re.sub(r"\s*\n\s*", " ", str(ss.get(f"f_idesc_{i}", ""))).strip()}
        if any(it.values()):
            out.append(it)
    return out

def parse_wt(text):
    """Actual Wt box ka text ('2 MT', '500 kg', '2.5 ton', 'Fixed', '5 MT fixed') ->
    (chhapne wala text, unit 'KG'/'MT'/'Fixed'). Unit na likha ho to KG."""
    t = str(text or "").strip()
    if not t:
        return "", "KG"
    low = t.lower()
    m = re.search(r"\d[\d,]*(?:\.\d+)?", t)
    n = m.group(0).replace(",", "") if m else ""
    fixed = "fix" in low
    low = re.sub(r"fix(ed)?", " ", low)   # '3mtfixed' jaisa likha ho to bhi MT pakde
    # number se chipka unit bhi chalega: 3MT, 3mt, 2.5ton, 500kg
    if re.search(r"(?<![a-z])(mt|m\.\s*t\.?|tons?|tonnes?|tn)(?![a-z])|टन", low):
        base = "MT"
    elif re.search(r"(kg|kgs|kilo|किलो)", low):
        base = "KG"
    else:
        base = "KG" if n else ""
    if fixed:
        return (f"{n} {base} FIXED".replace("  ", " ") if n else "FIXED"), "Fixed"
    return (f"{n} {base}" if n else t), (base or "KG")

def wtxt(d, which="weight"):
    """Chhapa jaane wala weight: '2 MT', '500 KG', 'FIXED'."""
    wunit = d.get("wunit") or "KG"
    v = str(d.get("weight", "") or "").strip()
    if wunit == "Fixed" and not v:
        return "FIXED"
    if v and not re.search(r"[A-Za-z\u0900-\u097F]", v):
        return f"{v} {wunit}"
    return v

def items_summary(items):
    """DB / list / WhatsApp ke liye chhota saar."""
    pk = [it["packages"] for it in items if it["packages"]]
    try:
        total = f"{sum(float(x) for x in pk):g}" if pk else ""
    except ValueError:
        total = " + ".join(pk)
    packing = ", ".join(dict.fromkeys(it["packing"] for it in items if it["packing"]))
    descr = "; ".join(it["descr"] for it in items if it["descr"])
    return total, packing, descr

# ---------- QR code ----------
def lr_qr_text(d):
    """QR mein LR ki zaroori details (scan karne par text dikhta hai)."""
    try:
        dd = dt.date.fromisoformat(d["date"]).strftime("%d-%m-%Y")
    except ValueError:
        dd = d["date"]
    goods = "; ".join(" ".join(x for x in (it["packages"], it["packing"], it["descr"]) if x) for it in (d.get("items") or []))
    rows = [("LR No", d["lr_no"]), ("Date", dd), ("From", d["frm"]), ("To", d["to"]), ("Consignor", d["consignor"]),
            ("Consignee", d["consignee"]), ("Truck", d["truck"]), ("Goods", goods[:70]),
            ("Wt", wtxt(d)), ("Freight", (d["ftype"] + " " + d["freight"]).strip()),
            ("Eway", d.get("ewaybill", "")), ("Inv", d.get("invoice", "")[:40])]
    return "\n".join(f"{k}: {v}" for k, v in rows if v)

import re, base64, hmac, hashlib, zlib

_F = ["lr_no", "date", "frm", "to", "consignor", "consignee", "truck", "weight", "wunit", "ftype", "freight", "advance", "rate", "runit",
      "value", "invoice", "consignor_gst", "consignee_gst", "po_no", "ewaybill", "consignor_addr", "consignee_addr", "truck_type", "driver", "driver_mob",
      "ocharge", "show_frt", "sign"]

def _qr_secret():
    return str(S.get("QR_SECRET") or "yashashri-voice-lr").encode()

def _clean(x):
    return str(x or "").replace("\x1f", " ").replace("\x1e", " ").replace("\x1d", " ")

def lr_token(d, descr_max=None):
    """LR ki saari details ek chhote, signed token mein (database ke bina link se LR wapas ban jaata hai)."""
    items = d.get("items") or []
    rows = []
    for it in items:
        ds = _clean(it["descr"])
        rows.append("\x1f".join([_clean(it["packages"]), _clean(it["packing"]), ds[:descr_max] if descr_max else ds]))
    q = dict(d); q["sign"] = "1" if d.get("sign", True) else "0"; q["show_frt"] = "1" if d.get("show_frt") else ""
    head = "\x1f".join(_clean(q.get(k, "")) for k in _F)
    raw = (head + "\x1d" + "\x1e".join(rows)).encode("utf-8")
    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    comp = co.compress(raw) + co.flush()
    sig = hmac.new(_qr_secret(), comp, hashlib.sha256).digest()[:6]
    return base64.urlsafe_b64encode(sig + comp).decode().rstrip("=")

def lr_from_token(tok):
    b = base64.urlsafe_b64decode(tok + "=" * (-len(tok) % 4))
    sig, comp = b[:6], b[6:]
    if not hmac.compare_digest(sig, hmac.new(_qr_secret(), comp, hashlib.sha256).digest()[:6]):
        raise ValueError("signature galat")
    do = zlib.decompressobj(-15)
    raw = do.decompress(comp, 20000).decode("utf-8")
    head, _, rest = raw.partition("\x1d")
    p = head.split("\x1f")
    d = {k: p[i] if i < len(p) else "" for i, k in enumerate(_F)}
    d["sign"] = d["sign"] != "0"; d["show_frt"] = d["show_frt"] == "1"; d["wunit"] = d["wunit"] or "KG"
    items = []
    for r in rest.split("\x1e") if rest else []:
        q = (r.split("\x1f") + ["", "", ""])[:3]
        items.append({"packages": q[0], "packing": q[1], "descr": q[2]})
    d["items"] = items
    d["packages"], d["packing"], d["descr"] = items_summary(items)
    return d

def lr_no_sig(no):
    return hmac.new(_qr_secret() + b"/no", _norm_no(no).encode("utf-8"), hashlib.sha256).hexdigest()[:16]

def lr_qr_payload(d):
    """APP_URL ho to QR mein LR kholne ka link, warna LR ki details ka text."""
    base = app_url()
    if base:
        if _sb() and S.get("QR_SECRET"):   # online save wali LR: chhota link = chhota, aasaani se scan hone wala QR
            from urllib.parse import quote
            no = str(d.get("lr_no", "")).strip()
            return base + "/?no=" + quote(no, safe="") + "&k=" + lr_no_sig(no)
        url = base + "/?lr=" + lr_token(d)
        if len(url) <= 560:
            return url      # isse lamba QR phone se scan nahi hota - tab LR ki details ka text
    return lr_qr_text(d)

def pdf_name(d):
    """PDF ki file ka naam = Consignor + LR number + date (search karna aasaan)."""
    import unicodedata
    def clean(x, n):
        t = "".join(ch if (unicodedata.category(ch)[0] in "LMN" or ch in " .-_") else " " for ch in str(x or ""))
        return re.sub(r"\s+", " ", t).strip(" .")[:n]
    try:
        ds = dt.date.fromisoformat(str(d.get("date"))).strftime("%d-%m-%Y")
    except Exception:
        ds = ""
    return " ".join(x for x in (clean(d.get("consignor"), 50), clean(d.get("lr_no"), 20), ds) if x) + ".pdf"

def fit_a4(pdf_bytes, landscape=True, margin=18):
    """Har page ko A4 par (printer ke kinare chhod kar) poora fit karo - koi column na kate."""
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz
        except ImportError:
            return pdf_bytes
    src = fitz.open(stream=pdf_bytes, filetype="pdf")
    out = fitz.open()
    W, H = (842, 595) if landscape else (595, 842)
    for i in range(len(src)):
        r = src[i].rect
        sc = min((W - 2 * margin) / r.width, (H - 2 * margin) / r.height)
        w, h = r.width * sc, r.height * sc
        x0, y0 = (W - w) / 2, margin if not landscape else (H - h) / 2
        pg = out.new_page(width=W, height=H)
        pg.show_pdf_page(fitz.Rect(x0, y0, x0 + w, y0 + h), src, i)
    out.set_metadata(src.metadata or {})
    return out.tobytes(garbage=3, deflate=True)

def _auto_dl(data, fname, mime="application/pdf"):
    """Save ke baad PDF apne aap download (browser mein)."""
    import streamlit.components.v1 as components, time as _t
    b64 = base64.b64encode(data).decode()
    components.html(f"""<!-- {_t.time()} --><script>
(function(){{ const s = atob("{b64}"); const a = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) a[i] = s.charCodeAt(i);
let W = window; try {{ if (window.parent && window.parent.document) W = window.parent; }} catch (e) {{}}
const l = W.document.createElement("a"); l.href = W.URL.createObjectURL(new W.Blob([a], {{type: "{mime}"}})); l.download = {json.dumps(fname)};
l.style.display = "none"; W.document.body.appendChild(l); l.click(); setTimeout(() => l.remove(), 2000); }})();
</script>""", height=0)

def _defer_cb(key):
    """Button ka kaam agle run mein (taaza details ke saath) - taaki aakhri bhara box bhi save/PDF mein aaye."""
    st.session_state["_defer"] = key

def _run_defer(key, cb, args=(), dl=None):
    ss = st.session_state
    if dl is not None and ss.get("_autodl") == key:
        ss.pop("_autodl", None)
        _auto_dl(dl[0], dl[1])
        st.download_button("⬇️ PDF download na hui ho to yahan dabayein", dl[0], file_name=dl[1], mime="application/pdf",
                           use_container_width=True, key="again_" + key)
    if ss.get("_defer") != key:
        return
    ss.pop("_defer", None)
    for m in ("msg2", "bmsg"):
        ss.pop(m, None)
    _before = {k: ss[k] for k in list(ss.keys()) if str(k).startswith(("msg", "bmsg"))}
    g = globals()
    _ob = g.get("open_bill_cb")
    if _ob:   # bill page kholna agle run ki shuruaat mein (menu ban chuka hai)
        g["open_bill_cb"] = lambda no, *a, **k: ss.__setitem__("_open_bill_next", no)
    try:
        r = cb(*args)
    finally:
        if _ob:
            g["open_bill_cb"] = _ob
    ok = r is True or (r is None and any(str(k).startswith(("msg", "bmsg")) and isinstance(v, (tuple, list)) and v and v[0] == "success"
                                         and _before.get(k) is not v for k, v in ss.items()))
    if dl is not None and ok:
        ss["_autodl"] = key
    st.rerun()

def print_button(pdf_bytes, label="🖨️ Print", key="p", auto=False):
    """Button dabate hi browser ka Print dialog khulta hai (PDF chhupi frame mein load hoti hai).
    Mobile par PDF naye tab mein khulti hai, wahan se Share > Print karein."""
    import streamlit.components.v1 as components
    b64 = base64.b64encode(pdf_bytes).decode()
    components.html(f"""
<style>
 body{{margin:0;font-family:"Source Sans Pro",sans-serif}}
 button{{width:100%;height:40px;border-radius:8px;border:1px solid rgba(49,51,63,.25);background:#fff;
   font-size:15px;cursor:pointer;color:#31333F}}
 button:hover{{border-color:#ff4b4b;color:#ff4b4b}}
</style>
<button id="b">{label}</button>
<script>
const b64 = "{b64}";
function blobUrl(){{
  const bin = atob(b64); const arr = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
  return URL.createObjectURL(new Blob([arr], {{type: "application/pdf"}}));
}}
document.getElementById("b").onclick = function(){{
  const url = blobUrl();
  if (/Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent)) {{ window.open(url, "_blank"); return; }}
  let f = document.getElementById("pf");
  if (f) f.remove();
  f = document.createElement("iframe");
  f.id = "pf"; f.style.position = "fixed"; f.style.width = "1px"; f.style.height = "1px";
  f.style.border = "0"; f.style.opacity = "0"; f.src = url;
  f.onload = function(){{
    setTimeout(function(){{
      try {{ f.contentWindow.focus(); f.contentWindow.print(); }}
      catch (e) {{ window.open(url, "_blank"); }}
    }}, 300);
  }};
  document.body.appendChild(f);
}};
if ({'true' if auto else 'false'} && !/Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent)) {{ document.getElementById("b").click(); }}
</script>""", height=44)

def pdf_to_png(pdf_bytes):
    try:
        try:
            import pymupdf as fz
        except ImportError:
            import fitz as fz
        doc = fz.open(stream=pdf_bytes, filetype="pdf")
        return doc[0].get_pixmap(dpi=140).tobytes("png")
    except Exception:
        return None

def _qr(text):
    """QR banata hai reportlab ke apne encoder se (koi extra library nahi chahiye)."""
    from reportlab.graphics.barcode import qrencoder
    q = qrencoder.QRCode(None, qrencoder.QRErrorCorrectLevel.L)
    q.addData(text)
    q.make()
    return q

def qr_matrix(text):
    q = _qr(text)
    n = q.getModuleCount()
    return [[bool(q.isDark(r, c)) for c in range(n)] for r in range(n)]

def qr_png(text, box=12, border=4):
    from PIL import Image
    m = qr_matrix(text)
    n = len(m)
    im = Image.new("1", ((n + 2 * border) * box,) * 2, 1)
    px = im.load()
    for r, row in enumerate(m):
        for c, v in enumerate(row):
            if v:
                for y in range((r + border) * box, (r + border + 1) * box):
                    for x in range((c + border) * box, (c + border + 1) * box):
                        px[x, y] = 0
    buf = io.BytesIO()
    im.convert("L").save(buf, "PNG")
    return buf.getvalue()

# ---------- PDF (white LR, original format) ----------
# Code string mein hai taaki Streamlit ka 'magic' har draw call ka None screen par na chhape.
_PDF_SRC = r'''
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth, registerFont
from reportlab.pdfbase.ttfonts import TTFont
_HERE = os.path.dirname(os.path.abspath(__file__))
LOGO = os.path.join(_HERE, "logo.png")
SIGN = os.path.join(_HERE, "signature.png")
STAMP = os.path.join(_HERE, "stamp.png")   # rubber stamp (bill par sign ke saath)
try:
    registerFont(TTFont("YReg", os.path.join(_HERE, "fonts", "Roboto-Regular.ttf")))
    registerFont(TTFont("YBold", os.path.join(_HERE, "fonts", "Roboto-SemiBold.ttf")))
    FR, FB = "YReg", "YBold"
except Exception:      # fonts folder na mile to bhi LR bane
    FR, FB = "Helvetica", "Helvetica-Bold"

INK, TXT, BLK, RED, GREY = (0.07, 0.07, 0.07), (0.20, 0.20, 0.20), (0, 0, 0), (220 / 255, 38 / 255, 38 / 255), (0.89, 0.89, 0.89)

def wrap_px(s, f, sz, w):
    """Text ko w chaudai mein lines mein todo. Bina space ke lambe shabd bhi tootenge."""
    out = []
    for part in str(s or "").split("\n"):
        cur = ""
        for wd in part.split():
            while stringWidth(wd, f, sz) > w and len(wd) > 1:
                n = len(wd)
                while n > 1 and stringWidth(wd[:n], f, sz) > w:
                    n -= 1
                if cur:
                    out.append(cur); cur = ""
                out.append(wd[:n]); wd = wd[n:]
            t = (cur + " " + wd).strip()
            if stringWidth(t, f, sz) > w:
                out.append(cur); cur = wd
            else:
                cur = t
        if cur:
            out.append(cur)
    return out

class Pen:
    """Yashashri ki LR copy ke naap par likhna: x 66..784, y 29 se neeche (sab naap ek hi scale par)."""
    X0, X1, IN0, IN1 = 66, 784, 81, 770

    def __init__(self, c, k=0.76, top=22):
        self.c, self.k, self.top = c, k, top

    def x(self, x):
        return 297.5 + (x - 425) * self.k

    def y(self, y):
        return 842 - self.top - (y - 29) * self.k

    def T(self, x, y, s, sz=10.9, f=None, rgb=TXT, al="l", maxw=None):
        s = re.sub(r"\s+", " ", str(s if s is not None else "")).strip(); f = f or FR
        if not s:
            return
        while maxw and stringWidth(s, f, sz) > maxw and sz > 6.5:
            sz -= 0.25
        tw, hs = stringWidth(s, f, sz), 100.0
        if maxw and tw > maxw:      # phir bhi na aaye to patla karo - khane se bahar kabhi nahi
            hs = 100.0 * maxw / tw; tw = maxw
        x0 = x - (tw / 2 if al == "c" else tw if al == "r" else 0)
        self.c.setFillColorRGB(*rgb)
        t = self.c.beginText(self.x(x0), self.y(y)); t.setFont(f, sz * self.k); t.setHorizScale(hs); t.textOut(s)
        self.c.drawText(t)

    def L(self, x1, y1, x2, y2, w=1.0, rgb=INK, dash=None):
        self.c.setStrokeColorRGB(*rgb); self.c.setLineWidth(w * self.k)
        self.c.setDash(*([dash] if dash else []))
        self.c.line(self.x(x1), self.y(y1), self.x(x2), self.y(y2)); self.c.setDash()

    def R(self, x1, y1, x2, y2, w=1.0, rgb=INK):
        self.c.setStrokeColorRGB(*rgb); self.c.setLineWidth(w * self.k)
        self.c.rect(self.x(x1), self.y(y2), (x2 - x1) * self.k, (y2 - y1) * self.k, stroke=1, fill=0)

    def I(self, path, x1, y1, x2, y2):
        try:
            self.c.drawImage(ImageReader(path), self.x(x1), self.y(y2), (x2 - x1) * self.k, (y2 - y1) * self.k,
                             preserveAspectRatio=True, anchor="c", mask="auto")
        except Exception:
            pass

    def QR(self, mat, x, y, size):
        n = len(mat); cq = size / n
        self.c.setFillColorRGB(0, 0, 0)
        for r_, row_ in enumerate(mat):
            k_ = 0
            while k_ < n:
                if row_[k_]:
                    e_ = k_
                    while e_ < n and row_[e_]:
                        e_ += 1
                    self.c.rect(self.x(x + k_ * cq), self.y(y + (r_ + 1) * cq), (e_ - k_) * cq * self.k, cq * self.k + 0.08, stroke=0, fill=1)
                    k_ = e_
                else:
                    k_ += 1

    def head(self, copy_name=""):
        """Company ka header - LR aur Invoice dono par ek jaisa. y = 158 par khatam."""
        self.T(759, 45, copy_name, 8.4, al="r")
        if os.path.exists(LOGO):
            self.I(LOGO, 110, 48, 213, 150)
        self.T(425, 70, cfg("COMPANY_NAME").upper(), 21.4, FB, RED, "c", maxw=420)
        mob = ", ".join(m.strip() for m in cfg("MOBILES").split(",") if m.strip())
        em, g, tid = cfg("EMAIL"), cfg("GSTIN"), cfg("TRANSPORTER_ID")
        lines = [ln for p in cfg("COMPANY_ADDRESS").split("\n") for ln in wrap_px(p, FR, 10.9, 400)][:3]
        lines += [x for x in (" | ".join(x for x in (f"Email: {em}" if em else "", f"Mobile: {mob}" if mob else "") if x),
                              f"GSTIN: {g}" if g else "", f"Transporter ID: {tid}" if tid else "") if x]
        st_ = min(14.5, 58 / max(1, len(lines) - 1))
        for i, ln in enumerate(lines):
            self.T(425, 88 + i * st_, ln, min(10.9, st_ * 0.85), al="c", maxw=410)
        self.L(81, 158, 770, 158, 2)

    def party(self, x1, y1, x2, y2, name, addr, gstin, state=""):
        """Naam + address upar, GSTIN sabse neeche."""
        self.R(x1, y1, x2, y2)
        w, sz = x2 - x1 - 8, 10.9
        room = y2 - y1 - (22 if gstin else 6) - (14 if state else 0)
        while True:
            nl, al_ = wrap_px(name, FR, sz, w), wrap_px(addr, FR, sz, w)
            st_ = sz * 1.33
            if (len(nl) + len(al_)) * st_ + 2 <= room or sz <= 6.5:
                break
            sz -= 0.25
        y = y1 + 3 + sz
        for ln in (nl + al_)[:max(1, int(room / st_))]:
            self.T(x1 + 4, y, ln, sz); y += st_
        if state:
            self.T(x1 + 4, y2 - (22 if gstin else 8), state, 10.4, maxw=w)
        if gstin:
            self.T(x1 + 4, y2 - 8, "GSTIN: " + gstin, 10.9, maxw=w)

def lr_date(x):
    try:
        return dt.date.fromisoformat(str(x)).strftime("%d-%b-%Y")
    except ValueError:
        return str(x or "")

def _items_print(d):
    items = d.get("items")
    if items is None:
        items = [{"packages": d.get("packages", ""), "packing": d.get("packing", ""), "descr": d.get("descr", "")}]
    out = [" ".join(str(it.get(k) or "").strip() for k in ("packages", "packing", "descr") if str(it.get(k) or "").strip()) for it in items]
    return [wrap_px(x, FR, 11.2, 588)[:5] or [""] for x in (out or [""])]

def lr_charge_rows(d):
    """'Other Charges' khane ki lines: sirf other charges, ya (tick ho to) Freight / Advance / Balance ke saath."""
    t = lr_totals(d); rows = [(n, inr(v) if v else "") for n, v in t["olist"]]
    if d.get("show_frt"):
        rows = [("Freight", inr(num(d.get("freight"))))] + rows
        if t["olist"] or t["adv"]:
            rows.append(("Total", inr(t["gross"])))
        if t["adv"]:
            rows += [("Less: Advance", inr(t["adv"])), ("Balance", inr(t["topay"]))]
    return rows

def make_pdf(d):
    """Yashashri Logistic ka LR - unki LR copy ke naap par, A4 portrait."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    c.setTitle(f"LR {d.get('lr_no', '')}")
    try:
        mat = qr_matrix(lr_qr_payload(d))
    except Exception:
        mat = None
    items = _items_print(d)
    # khane jitna saamaan ho utne hi badhte hain; ek item par sab kuch original copy ke naap par
    rh = [14 * (len(w) - 1) + (24 if i < len(items) - 1 else 42) for i, w in enumerate(items)]
    inv = [x for x in (f"PO No.: {d['po_no']}" if d.get("po_no") else "", f"E-way Bill No.: {d['ewaybill']}" if d.get("ewaybill") else "") if x]
    y_tab = 404.5 + sum(rh)
    chg = lr_charge_rows(d)
    y_box = y_tab + 24                                   # Other Charges ka khana
    y_boxe = y_box + max(58, 24 + 14 * len(chg))
    y_line = y_boxe + 7.5
    terms = [t for i, x in enumerate([x.strip() for x in cfg("TERMS").split("\n") if x.strip()]) for t in wrap_px(f"{i + 1}. {x}", FR, 8.9, 560)]
    y_term = y_line + 41
    y_te = max(y_term + 18.2 * len(terms) - 6, y_line + 125)
    y_sig = y_te + 116
    y_end = y_sig + 30
    k = min(0.76, 798 / (y_end - 29))                    # bahut lamba ho to poora LR thoda chhota, par ek hi page par
    val = lambda v: str(v or "").strip() or "-"

    for COPY in lr_copy_list():   # har copy ka alag page: Consignee / Consignor / Driver / Transporter
        p = Pen(c, k)
        p.R(66, 29, 784, y_end, 1.2)
        p.head(COPY)
        for x1, x2, lab, v in ((81, 303, "LR No:", d.get("lr_no")), (314, 537, "Party Invoice/Challan No:", d.get("invoice")), (548, 770, "Date:", lr_date(d.get("date")))):
            p.T(x1 + 2, 184.5, lab, 10.9); p.R(x1, 188.5, x2, 211); p.T(x1 + 4, 203.5, v, maxw=x2 - x1 - 8)
        for x1, lab in ((81, "Consignor Name & Address:"), (314, "Consignee Name & Address:"), (548, "Truck & Route Details:")):
            p.T(x1 + 2, 233, lab, 10.9)
        p.party(81, 237.5, 303, 357.5, d.get("consignor"), d.get("consignor_addr"), str(d.get("consignor_gst") or "").strip().upper())
        p.party(314, 237.5, 537, 357.5, d.get("consignee"), d.get("consignee_addr"), str(d.get("consignee_gst") or "").strip().upper())
        p.R(548, 237.5, 770, 357.5)
        for i, (lab, v) in enumerate((("Truck No:", d.get("truck")), ("Truck Type:", d.get("truck_type")), ("From:", d.get("frm")), ("To:", d.get("to")),
                                      ("Driver Name:", d.get("driver")), ("Driver Mobile:", d.get("driver_mob")), ("Payment Mode:", d.get("ftype")))):
            p.T(551, 252.2 + i * 16.3, lab, 11); p.T(765, 252.2 + i * 16.3, val(v), al="r", maxw=135)
        p.L(81, 366, 770, 366, 2)
        # ---------- saamaan ----------
        p.R(81, 382, 770, y_tab); p.L(81, 404.5, 770, 404.5); p.L(110.5, 382, 110.5, y_tab); p.L(711.5, 382, 711.5, y_tab)
        p.T(95.5, 397, "No.", f=FB, al="c"); p.T(410, 397, "Description", f=FB, al="c"); p.T(740, 397, "Weight", f=FB, al="c")
        y = 404.5
        for i, (w, h) in enumerate(zip(items, rh)):
            if i:
                p.L(81, y, 711.5, y, 0.6)
            p.T(95.5, y + h / 2 + 4, str(i + 1), al="c")
            for j, ln in enumerate(w):
                p.T(114, y + 15 + 14 * j, ln, maxw=592)
            y += h
        p.T(117, y_tab - 8, "Invoice Amount: " + str(d.get("value") or ""), maxw=300 if inv else 585)
        if inv:
            p.T(706, y_tab - 8, "   |   ".join(inv), 10.4, al="r", maxw=280)
        p.T(765, (404.5 + y_tab) / 2 + 4, wtxt(d), al="r", maxw=50)
        p.L(81, y_tab + 15.5, 770, y_tab + 15.5, 1.5, GREY)
        # ---------- bank + other charges ----------
        y = y_tab + 35
        for lab, key in (("Account Name", "BANK_HOLDER"), ("Bank Name", "BANK_NAME"), ("Account No.", "BANK_AC"), ("IFSC Code", "BANK_IFSC")):
            if cfg(key):
                p.T(81, y, f"{lab}: {cfg(key)}", 10.9, maxw=335); y += 14.5
        p.R(429, y_box, 770, y_boxe)
        p.T(433, y_box + 15, "Other Charges:", 10.7, FB, BLK); p.L(433, y_box + 19, 765, y_box + 19)
        for i, (lab, v) in enumerate(chg):
            bold = FB if lab in ("Total", "Balance") else None
            zs = 12.8 if lab == "Total" else 10.6   # Total bada aur bold
            p.T(436, y_box + 32 + 14 * i, lab, zs, bold, maxw=235); p.T(762, y_box + 32 + 14 * i, v, zs, bold, al="r", maxw=85)
        p.L(81, y_line, 770, y_line, 1.5, GREY)
        # ---------- shartein + QR ----------
        p.T(81, y_line + 21.5, "Terms & Conditions:", 16, rgb=BLK)
        for i, ln in enumerate(terms):
            p.T(86, y_term + 2 + 18.2 * i, ln, 8.9)
        if mat:
            p.QR(mat, 662, y_line + 6, 104)
            p.T(714, y_line + 120, "Scan to open LR", 7.5, al="c")
        p.L(81, y_te, 770, y_te, 1.5, GREY)
        # ---------- signature ----------
        p.L(81, y_sig, 226, y_sig, 0.8, (0.45, 0.45, 0.45), [3 * k, 2 * k]); p.T(81, y_sig + 12, "Consignor's Signature", 10.9)
        p.L(582, y_sig, 727, y_sig, 0.8, (0.45, 0.45, 0.45), [3 * k, 2 * k]); p.T(654.5, y_sig + 12, "Consignee's Signature", 10.9, al="c")
        if d.get("sign", True) and os.path.exists(SIGN):   # signature upload ho tabhi beech mein company ka sign
            p.I(SIGN, 330, y_sig - 62, 510, y_sig - 2)
            p.T(420, y_sig + 12, "For " + cfg("COMPANY_NAME").upper(), 10.9, al="c", maxw=260)
        c.showPage()
    c.save()
    return buf.getvalue()

def make_bill_pdf(d, b):
    """Invoice - LR wale hi roop mein (wahi header, logo, khane), A4. Bahut LR hon to agle page par jaata hai."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    c.setTitle(f"Invoice {b.get('inv_no', '')}")
    LIM = 1078.0
    rate, igst, taxable, tax, grand = tax_calc(b)
    mode, blines = tax_mode(b.get("tax")), bill_lines(d, b)
    lrs = b.get("lrs") or [str(d.get("lr_no", ""))]
    lrs = [x for x in (lr_show(x) for x in lrs) if x]   # bina LR wale bill mein LR No khaali
    lr_txt = ", ".join(lrs) if len(lrs) <= 4 else f"{lrs[0]} ... {lrs[-1]} ({len(lrs)} LR)"
    copies = [x.strip().upper() for x in str(cfg("BILL_COPIES", "ORIGINAL FOR RECIPIENT")).split(",") if x.strip()] or [""]
    try:
        mat = qr_matrix(bill_qr_payload(d, b))
    except Exception:
        mat = None
    st_txt = lambda s: f"State: {GST_STATES[s]} ({s})" if s in GST_STATES else ""
    if b.get("ship_same", True):
        ship = (b.get("buyer"), b.get("buyer_addr"), b.get("buyer_gstin"), b.get("buyer_state"))
    else:
        ship = (b.get("shipto"), b.get("ship_addr"), b.get("ship_gstin"), b.get("ship_state"))
    dn = str(b.get("dn") or "")
    det = [(l, v) for l, v in (("Vehicle No:", b.get("vehicle")), ("Destination:", b.get("dest")), ("Dispatched By:", b.get("through")),
                               ("Delivery Note:", dn if dn != ", ".join(lrs) else ""), ("LR Date:", lr_date(b.get("dn_date"))),
                               ("Dispatch Doc:", b.get("disp_doc") if str(b.get("disp_doc") or "") != ", ".join(lrs) else ""),
                               ("Order No:", b.get("order")), ("Reference:", b.get("ref")), ("Other Ref:", b.get("other")), ("LR-RR No:", b.get("lading"))) if str(v or "").strip()]
    CX = [81, 107, 160, 432, 490, 556, 645, 770]
    rows = []
    for i, x in enumerate(blines):
        w = wrap_px(str(x.get("descr", "")).upper(), FR, 10.2, CX[3] - CX[2] - 10)[:5] or [""]
        rows.append((i + 1, x, w, 13 * len(w) + 10))
    rem = wrap_px(b.get("remarks"), FR, 10.4, 610)[:3]
    aw = wrap_px("Amount Chargeable (in words): " + amount_words(grand), FB, 10.6, 610)[:2]
    # total ke neeche ka hissa kitna ooncha hai
    foot = 22 + 14 * len(aw) + 10 + (90 if mode != "NONE" else 0) + 118 + (14 * len(rem) + 6 if rem else 0) + 34 + 118
    Y1, Y2 = 384.0, 206.0      # table kahan se shuru: pehla page / agle page
    pages, cur, y = [], [], Y1 + 22
    for r in rows:
        if cur and y + r[3] > LIM - 24:
            pages.append(cur); cur = []; y = Y2 + 22
        cur.append(r); y += r[3]
    if y + foot > LIM and cur:
        last = []
        if len(cur) > 1:
            last = [cur.pop()]     # aakhri line total ke saath hi rahe
        elif pages:
            last, cur = cur, []
        if cur:
            pages.append(cur)
        pages.append(last)
    else:
        pages.append(cur)

    for COPY in copies:
        for pn, page in enumerate(pages):
            p = Pen(c); end = pn == len(pages) - 1
            p.head(COPY)
            p.T(425, 176, "INVOICE", 14, FB, BLK, "c")
            if len(pages) > 1:
                p.T(770, 176, f"Page {pn + 1} of {len(pages)}", 9.5, al="r")
            if pn == 0:
                for x1, x2, lab, v in ((81, 303, "Invoice No:", b.get("inv_no")), (314, 537, "LR No:", lr_txt), (548, 770, "Date:", lr_date(b.get("inv_date")))):
                    p.T(x1 + 2, 196, lab, 10.9); p.R(x1, 200, x2, 222.5); p.T(x1 + 4, 215, v, maxw=x2 - x1 - 8)
                for x1, lab in ((81, "Buyer (Bill to):"), (314, "Consignee (Ship to):"), (548, "Dispatch Details:")):
                    p.T(x1 + 2, 241, lab, 10.9)
                p.party(81, 245.5, 303, 365.5, b.get("buyer"), b.get("buyer_addr"), b.get("buyer_gstin"), st_txt(b.get("buyer_state")))
                p.party(314, 245.5, 537, 365.5, ship[0], ship[1], ship[2], st_txt(ship[3]))
                p.R(548, 245.5, 770, 365.5)
                st_ = min(16.3, 114 / max(1, len(det)))
                for i, (lab, v) in enumerate(det):
                    p.T(551, 260 + i * st_, lab, min(11, st_ * 0.9)); p.T(765, 260 + i * st_, v, min(11, st_ * 0.9), al="r", maxw=132)
                p.L(81, 374, 770, 374, 2)
            else:
                p.T(83, 196, f"Invoice No: {b.get('inv_no', '')}      Date: {lr_date(b.get('inv_date'))}      Buyer: {b.get('buyer', '')}", 10.9, maxw=685)
            y0 = Y1 if pn == 0 else Y2
            p.L(81, y0, 770, y0); p.L(81, y0 + 22, 770, y0 + 22)
            for i, lab in enumerate(("No.", "LR No.", "Description", "HSN/SAC", "Quantity", "Rate (₹)", "Amount (₹)")):
                p.T((CX[i] + CX[i + 1]) / 2, y0 + 15, lab, 10.6, FB, al="c", maxw=CX[i + 1] - CX[i] - 4)
            y = y0 + 22
            for sn, x, w, h in page:
                ym = y + 15
                p.T(94, ym, str(sn), 10.4, al="c"); p.T(133.5, ym, lr_show(x.get("lr_no")), 10.4, al="c", maxw=49)
                for j, ln in enumerate(w):
                    p.T(165, ym + 13 * j, ln, 10.2)
                p.T(461, ym, b.get("hsn"), 10.4, al="c", maxw=54); p.T(523, ym, x.get("qty"), 10.4, al="c", maxw=62)
                p.T(641, ym, rate_txt(x), 10.4, al="r", maxw=82); p.T(765, ym, inr(num(x.get("amount"))), 10.8, al="r", maxw=117)
                y += h
                p.L(81, y, 770, y, 0.6)
            if not end:
                p.T(765, y + 15, "Continued on next page ...", 9.5, al="r")
                for xv in CX:
                    p.L(xv, y0, xv, y)
                p.R(66, 29, 784, y + 26, 1.2); c.showPage(); continue
            yt = y + 22                      # Total
            p.L(81, yt, 770, yt)
            for xv in CX:
                p.L(xv, y0, xv, yt if xv in (81, 490, 556, 645, 770) else y)
            p.T(484, y + 16, "TOTAL", 14.5, f=FB, al="r"); p.T(523, y + 16, qty_total(blines) if len(blines) > 1 else blines[0].get("qty"), 11.5, FB, al="c", maxw=62)
            p.T(765, y + 16.5, "Rs. " + inr(grand), 15, FB, BLK, "r", maxw=117)
            y = yt + 16
            for ln in aw:
                p.T(83, y, ln, 10.6, FB); y += 14
            p.T(770, yt + 16, "E. & O.E", 9.5, al="r")
            y -= 4
            if mode != "NONE":               # RCM: tax dikhta hai, total mein nahi judta
                if igst:
                    cols, heads = [81, 300, 430, 500, 630, 770], ["HSN/SAC", "Taxable Value", "IGST %", "IGST Amount", "Total Tax"]
                    vals = [b.get("hsn"), inr(taxable), f"{rate:g}%", inr(tax), inr(tax)]
                else:
                    half = round(tax / 2, 2)
                    cols, heads = [81, 190, 310, 370, 475, 535, 640, 770], ["HSN/SAC", "Taxable Value", "CGST %", "CGST Amount", "SGST %", "SGST Amount", "Total Tax"]
                    vals = [b.get("hsn"), inr(taxable), f"{rate / 2:g}%", inr(half), f"{rate / 2:g}%", inr(round(tax - half, 2)), inr(tax)]
                p.R(81, y, 770, y + 40); p.L(81, y + 20, 770, y + 20)
                for i, (h_, v) in enumerate(zip(heads, vals)):
                    m_, w_ = (cols[i] + cols[i + 1]) / 2, cols[i + 1] - cols[i] - 6
                    p.T(m_, y + 14, h_, 10.2, FB, al="c", maxw=w_); p.T(m_, y + 34, v, 10.4, al="c", maxw=w_)
                    if i:
                        p.L(cols[i], y, cols[i], y + 40)
                p.T(83, y + 55, "Tax Amount (in words): " + amount_words(tax), 10.2, maxw=685)
                p.T(83, y + 70, "Amount of tax subject to Reverse Charge (RCM): Yes - tax payable by recipient, not added to the total.", 10.2, maxw=685)
                y += 86
            p.L(81, y, 770, y, 1.5, GREY)
            yb = y + 20                      # bank + QR
            p.T(81, yb, "Bank Details:", 11.2, FB, BLK)
            for lab, key in (("Account Name", "BANK_HOLDER"), ("Bank Name", "BANK_NAME"), ("Account No.", "BANK_AC"), ("Branch", "BANK_BRANCH"), ("IFSC Code", "BANK_IFSC")):
                if cfg(key):
                    yb += 15; p.T(81, yb, f"{lab}: {cfg(key)}", 11, maxw=540)
            if mat:
                p.QR(mat, 672, y + 5, 94); p.T(719, y + 109, "Scan to open Invoice", 7.5, al="c")
            y += 114
            p.L(81, y, 770, y, 1.5, GREY)
            y += 16
            if rem:
                for i, ln in enumerate(rem):
                    p.T(81, y, ("Remarks: " if i == 0 else "") + ln, 10.4, maxw=685); y += 14
                y += 4
            p.T(81, y, "Declaration: We declare that this invoice shows the actual price of the services described and that all particulars are true and correct.", 9.6, maxw=689)
            y += 10
            ys = y + 88                      # signature
            p.L(81, ys, 226, ys, 0.8, (0.45, 0.45, 0.45), [2.3, 1.5]); p.T(81, ys + 12, "Customer's Seal and Signature", 10.9)
            p.T(770, y + 10, "For " + cfg("COMPANY_NAME").upper(), 11.2, FB, al="r", maxw=300)
            if os.path.exists(STAMP):
                p.I(STAMP, 600, y + 14, 770, ys - 2)
            if b.get("sign", True) and os.path.exists(SIGN):
                p.I(SIGN, 610, y + 18, 760, ys - 4)
            p.T(770, ys + 12, "Authorised Signatory", 10.9, al="r")
            p.R(66, 29, 784, ys + 26, 1.2)
            p.T(425, ys + 38, "This is a Computer Generated Invoice", 8.5, al="c")
            c.showPage()
    c.save()
    return buf.getvalue()
'''
exec(compile(_PDF_SRC, 'pdf_code', 'exec'), globals())

def prep_png(data, ink=None, max_w=700):
    """Logo/signature ki photo ko transparent PNG banata hai (light ya kaale background se)."""
    from PIL import Image, ImageFilter, ImageDraw
    im = Image.open(io.BytesIO(data))
    im.load()
    if im.width > 1100:
        im = im.resize((1100, int(im.height * 1100 / im.width)), Image.LANCZOS)
    if im.mode in ("RGBA", "LA") and im.getchannel("A").getextrema()[0] < 250:
        out = im.convert("RGBA")
    else:
        g = im.convert("L")
        mean = g.resize((1, 1), Image.BOX).getpixel((0, 0))
        if mean > 100:      # halka background (safed/copy ka kaagaz), gehri lakeer
            import numpy as np
            a = np.asarray(im.convert("RGB")).astype(np.float32)
            gg = a.mean(axis=2)
            gi = Image.fromarray(gg.astype(np.uint8))
            bg = np.asarray(gi.filter(ImageFilter.MaxFilter(23)).filter(ImageFilter.GaussianBlur(18))).astype(np.float32)
            al = np.clip((np.clip(bg - gg, 0, 255) - 38) / 45.0, 0, 1)
            al = al ** 0.7                               # halki lakeer thodi gehri
            strong = al > 0.8
            if ink:
                col = tuple(ink)                         # signature: tay kiya hua ink rang
            else:                                        # logo: photo ka apna rang (aam taur par kaala)
                col = tuple(int(x) for x in (np.median(a[strong], axis=0) if strong.sum() > 50 else (0, 0, 0)))
            out = Image.new("RGBA", im.size, col + (0,))
            out.putalpha(Image.fromarray((al * 255).astype(np.uint8)))
        else:               # kaala background, patli outline wali lakeer
            mask = g.point(lambda v: 255 if v > 8 else 0).filter(ImageFilter.MaxFilter(3))
            fl = mask.copy()
            ImageDraw.floodfill(fl, (0, 0), 128)
            filled = fl.point(lambda v: 0 if v == 128 else 255).filter(ImageFilter.MinFilter(3))
            alpha = filled.filter(ImageFilter.GaussianBlur(1.2))
            out = Image.new("RGBA", im.size, tuple(ink or (10, 25, 140)) + (0,))
            out.putalpha(alpha)
    box = out.getchannel("A").point(lambda v: 255 if v > 20 else 0).getbbox()
    if box:
        m = 6
        out = out.crop((max(0, box[0] - m), max(0, box[1] - m), min(out.width, box[2] + m), min(out.height, box[3] + m)))
    if out.width > max_w:
        out = out.resize((max_w, int(out.height * max_w / out.width)), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue()

IMGS = {"logo": LOGO, "sign": SIGN, "stamp": STAMP}

def img_save(kind, png):
    with open(IMGS[kind], "wb") as f:
        f.write(png)
    if _sb():   # online: restart ke baad bhi rahe
        _sb_put(f"__IMG_{kind.upper()}__", base64.b64encode(png).decode())

@st.cache_resource(show_spinner=False)
def _restore_imgs():
    """Online app restart hone par logo / signature / stamp Supabase se wapas laao (app start par ek baar)."""
    if _sb():
        for kind, path in IMGS.items():
            v = _sb_get(f"__IMG_{kind.upper()}__")
            if v:
                with open(path, "wb") as f:
                    f.write(base64.b64decode(v))
    return True

try:
    _restore_imgs()
except Exception:
    pass   # Supabase abhi na mile to bhi app chale; agli baar phir koshish hogi

# ---------- WhatsApp par PDF bhejna (Meta WhatsApp Cloud API) ----------
def wa_ready():
    return bool(S.get("WA_TOKEN") and S.get("WA_PHONE_ID"))

def wa_number(raw):
    n = "".join(ch for ch in str(raw or "") if ch.isdigit())
    return "91" + n if len(n) == 10 else n

def send_wa(pdf_bytes, fname, to, caption, summary):
    """PDF ko WhatsApp par bhejta hai. WA_TEMPLATE ho to approved template (kabhi bhi chalta hai),
    warna seedha document (sirf tab jab samne wale ne pichhle 24 ghante mein business number ko message kiya ho)."""
    import requests
    ver = S.get("WA_API_VERSION", "v25.0")
    base = f"https://graph.facebook.com/{ver}/{S['WA_PHONE_ID']}"
    head = {"Authorization": "Bearer " + str(S["WA_TOKEN"])}
    r = requests.post(base + "/media", headers=head, timeout=60,
                      data={"messaging_product": "whatsapp", "type": "application/pdf"},
                      files={"file": (fname, pdf_bytes, "application/pdf")})
    if r.status_code >= 300:
        raise RuntimeError("PDF upload fail: " + r.text[:300])
    media_id = r.json()["id"]
    to = wa_number(to)
    if S.get("WA_TEMPLATE"):
        msg = {"messaging_product": "whatsapp", "to": to, "type": "template",
               "template": {"name": S["WA_TEMPLATE"], "language": {"code": S.get("WA_LANG", "en")},
                            "components": [
                                {"type": "header", "parameters": [{"type": "document", "document": {"id": media_id, "filename": fname}}]},
                                {"type": "body", "parameters": [{"type": "text", "text": summary}]}]}}
    else:
        msg = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": "document",
               "document": {"id": media_id, "filename": fname, "caption": caption}}
    r = requests.post(base + "/messages", headers=head, json=msg, timeout=60)
    if r.status_code >= 300:
        raise RuntimeError(r.text[:400])
    return r.json()

def wa_after_download(pdf_bytes, fname, to, caption, summary):
    try:
        send_wa(pdf_bytes, fname, to, caption, summary)
        st.session_state["msg2"] = ("success", f"PDF WhatsApp par {wa_number(to)} ko bhej diya gaya.")
    except Exception as e:
        st.session_state["msg2"] = ("error", f"WhatsApp par nahi gaya: {e}")

MIME = {"wav": "audio/wav", "mp3": "audio/mp3", "m4a": "audio/aac", "aac": "audio/aac",
        "ogg": "audio/ogg", "opus": "audio/ogg", "oga": "audio/ogg", "flac": "audio/flac"}

def do_fill():
    ss = st.session_state
    text = ss.get("spoken", "").strip()
    g = ss.get("audio_gen", 0)
    up, mic = ss.get(f"upl_{g}"), ss.get(f"mic_{g}")
    src = up or mic
    try:
        if not (S.get("GEMINI_API_KEY") or S.get("ANTHROPIC_API_KEY")):
            ss["msg"] = ("error", "API key nahi mili. .streamlit/secrets.toml mein GEMINI_API_KEY daalein, phir app dobara chalayein. Tab tak form haath se bhar sakte hain.")
            return
        if src is not None:
            data = src.getvalue()
            h = hash(data)
            if ss.get("last_audio") != h or not text:
                ext = (src.name.rsplit(".", 1)[-1].lower() if up else "wav")
                mime = MIME.get(ext, "audio/wav")
                fname = "voice." + ("ogg" if ext in ("opus", "oga") else ext)
                ss["spoken"] = text = transcribe(data, mime, fname)
                ss["last_audio"] = h
        if not text:
            ss["msg"] = ("warning", "Pehle bolein, audio file upload karein ya likhein.")
            return
        filled = apply(extract(text))
        empty = [LABEL[k] for k in CORE_KEYS if not ss["f_" + k]]
        if not get_items(ss):
            empty.insert(0, "Items")
        if filled:
            m = f"{len(filled)} field bhare: " + ", ".join(filled) + "."
            if empty:
                m += " Baaki haath se bharein: " + ", ".join(empty) + "."
            ss["msg"] = ("success", m + " Check karke theek karein.")
        else:
            ss["msg"] = ("warning", "Awaaz/text mein koi field nahi mila. Form haath se bhar sakte hain, ya dobara bolkar dekhein.")
    except Exception as e:
        ss["msg"] = ("error", f"Error: {e}")

def add_item():
    if st.session_state["n_items"] < MAXI:
        st.session_state["n_items"] += 1

def del_item():
    n = st.session_state["n_items"]
    if n > 1:
        for p in ("ipk", "ipack", "idesc"):
            st.session_state[f"f_{p}_{n - 1}"] = ""
        st.session_state["n_items"] = n - 1

def _lr_key_del(key):
    """Edit mein LR ka number badla (ya purane number mein space tha) to purani entry hatao."""
    sb = _sb()
    if sb:
        import requests
        _chk(requests.delete(sb[0] + "/rest/v1/" + SB_TABLE, headers=sb[1], params={"lr_no": "eq." + str(key)}, timeout=20))
    else:
        with db() as c:
            c.execute("delete from lr where lr_no=?", (str(key),))
    st.cache_data.clear()


def save_current(d, auto=False):
    """LR ko save/update karta hai. auto=True: PDF download par apne aap."""
    ss = st.session_state
    no = str(d.get("lr_no", "")).strip()
    d = dict(d, lr_no=no)   # LR number ke aage-peeche ka space hata do
    _old_edit = ss.get("edit_lr")
    if not no or not d["consignor"] or not d["consignee"]:
        ss["msg2"] = ("warning" if auto else "error", "LR No, Consignor aur Consignee zaroori hain" + (" - isliye LR save nahi hua." if auto else "."))
        return False
    try:
        if lr_exists(no) and _norm_no(_old_edit) != _norm_no(no):
            ss["msg2"] = ("error", f"LR {no} pehle se saved hai, naya save nahi hua. LR number badlein, ya 'Saved LR' se use edit karein.")
            return False
        was = _norm_no(_old_edit) == _norm_no(no)
        lr_save(d)
        if str(_old_edit or "").strip() and str(_old_edit) != no:   # number badla / purane mein space tha
            try:
                _lr_key_del(_old_edit)
            except Exception:
                pass
        ss["edit_lr"] = no
        ss["msg2"] = ("success", f"LR {no} " + ("update ho gaya." if was else "save ho gaya."))
        return True
    except Exception as e:
        ss["msg2"] = ("error", f"LR save nahi hua: {e}")
        return False

def lr_save_problem(d):
    """LR save kyun nahi ho sakta (khaali = sab theek). Isse PDF/Print button tabhi chalte hain jab LR save ho."""
    no = str(d.get("lr_no", "") or "").strip()
    miss = [n for n, v in (("LR No", no), ("Consignor", d.get("consignor")), ("Consignee", d.get("consignee"))) if not str(v or "").strip()]
    if miss:
        return ", ".join(miss) + " bharna zaroori hai."
    if _norm_no(no) in lr_numbers() and str(st.session_state.get("edit_lr") or "").strip() != no:
        return f"LR {no} pehle se saved hai. Naya LR number daalein, ya 'Saved LR' se use Edit karein."
    return ""

def save_print_cb(d):
    """Save + Print: pehle LR save, phir print khulega."""
    if save_current(d):
        st.session_state["do_print_lr"] = True

def dl_cb(d, *wa):
    save_current(d, auto=True)
    if wa:
        wa_after_download(*wa)

def edit_lr_cb(d):
    for _pick_clear_ in ("consignor", "consignee", "frm", "to"):
        st.session_state["pick_" + _pick_clear_] = None
    ss = st.session_state
    for k in KEYS:
        ss["f_" + k] = str(d.get(k, "") or "")
    items = d.get("items") or []
    ss["n_items"] = max(1, min(len(items), MAXI))
    for i in range(MAXI):
        it = items[i] if i < len(items) else {}
        ss[f"f_ipk_{i}"] = str(it.get("packages", "") or "")
        ss[f"f_ipack_{i}"] = str(it.get("packing", "") or "")
        ss[f"f_idesc_{i}"] = str(it.get("descr", "") or "")
    ss["f_ftype"] = d.get("ftype") if d.get("ftype") in ("TBB", "To Pay", "Paid") else "TBB"
    ss["f_weight"] = wtxt(d, "weight")
    ss["f_sign"] = bool(d.get("sign", True))
    gm = gst_master()
    ss["f_cnor_gst"] = d.get("consignor_gst") or gm.get(_pkey(d.get("consignor")), "")
    ss["f_cnee_gst"] = d.get("consignee_gst") or gm.get(_pkey(d.get("consignee")), "")
    for who in ("consignor", "consignee"):
        ss[f"f_{who}_addr"] = d.get(who + "_addr") or bill_parties().get(_pkey(d.get(who)), {}).get("addr", "")
    ss["f_po"] = d.get("po_no", "")
    ss["f_show_frt"] = bool(d.get("show_frt"))
    ss["f_runit"] = d.get("runit") if d.get("runit") in RATE_UNITS else "MT"
    try:
        ss["f_date"] = dt.date.fromisoformat(str(d.get("date")))
    except ValueError:
        ss["f_date"] = dt.date.today()
    ss["edit_lr"] = d["lr_no"]
    ss["page"] = "Naya LR"

def _lr_rate_cb():
    """LR form: Rate ya unit badla to Freight = Weight x Rate."""
    ss = st.session_state
    w, wu = parse_wt(ss.get("f_weight", ""))
    a = rate_amount(f"{w} {wu}" if w else "", ss.get("f_rate"), ss.get("f_runit"))
    if a is not None:
        ss["f_freight"] = f"{a:.2f}".rstrip("0").rstrip(".")

@st.fragment
def _party_block():
    """Consignor/Consignee aur From/To: dropdown chunne par sirf ye hissa dobara chalta hai - jaldi select hota hai."""
    for who, gk in (("consignor", "f_cnor_gst"), ("consignee", "f_cnee_gst")):
        _pn = party_names()
        # dropdown hamesha dikhe - list khaali ho tab bhi
        st.selectbox(f"📋 Saved {who} chunein", _pn, index=None, key="pick_" + who,
                     placeholder="Naam type karke dhoondhein, ya neeche naya naam likhein" if _pn
                                 else "Abhi khaali - LR save karte hi naam yahan aa jaayenge",
                     on_change=_party_pick_cb, args=(who,))
        n1, n2 = st.columns([2, 1])
        n1.text_input(who.capitalize(), key="f_" + who, on_change=_party_gst_cb, args=(who,))
        n2.text_input(f"{who.capitalize()} GSTIN", key=gk, on_change=_gst_upper_cb, args=(gk,),
                      placeholder="ek baar daalne par yaad rahega")
        g = str(st.session_state.get(gk, "")).strip()
        if g and not GSTIN_RE.match(g):
            n2.caption("⚠️ GSTIN sahi nahi lag raha (15 akshar, jaise 27AABCG7301E1Z1)")
        st.text_area(f"{who.capitalize()} Address", key=f"f_{who}_addr", height=72, placeholder="ek baar daalne par yaad rahega")
    c1, c2 = st.columns(2)
    _pl = place_names()
    for col_, k, lab in ((c1, "frm", "From"), (c2, "to", "To")):
        col_.selectbox(f"📋 Saved {lab} chunein", _pl, index=None, key="pick_" + k,
                       placeholder="Jagah type karke dhoondhein" if _pl else "Abhi khaali - LR save hote hi aayega",
                       on_change=_place_pick_cb, args=(k,))
        col_.text_input(lab, key="f_" + k)
    _okp = all(str(st.session_state.get("f_" + _w) or "").strip() for _w in ("consignor", "consignee"))
    if not st.session_state.get("_pb_full") and st.session_state.get("_pb_okp") != _okp:
        st.session_state["_pb_okp"] = _okp
        st.rerun()   # dono party bhar gaye/khaali hue: poora page taaza (Save button chalu/band)
    st.session_state["_pb_okp"] = _okp

def reset_form():
    for _pick_clear_ in ("consignor", "consignee", "frm", "to"):
        st.session_state["pick_" + _pick_clear_] = None
    st.session_state["edit_lr"] = None
    st.session_state["n_items"] = 1
    for i in range(MAXI):
        for p in ("ipk", "ipack", "idesc"):
            st.session_state[f"f_{p}_{i}"] = ""
    for k in KEYS:
        st.session_state["f_" + k] = ""
    st.session_state["f_ftype"] = "TBB"
    st.session_state["f_cnor_gst"] = ""; st.session_state["f_cnee_gst"] = ""; st.session_state["f_po"] = ""
    st.session_state["f_runit"] = "MT"; st.session_state["f_show_frt"] = False
    st.session_state["spoken"] = ""
    st.session_state["last_audio"] = None
    # mic recording aur upload ki hui file bhi hatao: naya key = naya khaali widget
    _g = st.session_state.get("audio_gen", 0)
    for _k in (f"mic_{_g}", f"upl_{_g}"):
        st.session_state.pop(_k, None)
    st.session_state["audio_gen"] = _g + 1

# ---------- BILL / INVOICE (har LR ka ek bill, GST invoice format) ----------
GST_STATES = {"01": "Jammu & Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura", "17": "Meghalaya",
    "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra & Nagar Haveli and Daman & Diu", "27": "Maharashtra", "29": "Karnataka", "30": "Goa",
    "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry", "35": "Andaman & Nicobar Islands",
    "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh", "97": "Other Territory"}
TAX_OPTS = {   # GST: RCM 5% ki table dikhe (total mein nahi judta) | Non GST: tax ka kuch nahi chhapta
    "RCM5": "GST (RCM 5%)",
    "NONE": "Non GST",
}

def tax_mode(v):
    """Purane bill/party mein 5%/12%/18% wala option tha - ab GST matlab RCM 5%."""
    v = str(v or "")
    return "RCM5" if v.startswith(("RCM", "FCM")) else "NONE"
TAX_RATE = {"NONE": 0, "RCM5": 5, "FCM5": 5, "FCM12": 12, "FCM18": 18}

def state_of(gstin, fallback=""):
    """GSTIN ke pehle 2 ank se state code. Na ho to fallback code."""
    g = str(gstin or "").strip()
    code = g[:2] if len(g) >= 2 and g[:2].isdigit() else str(fallback or "")
    return code, GST_STATES.get(code, "")

def inr(x):
    """Indian style: 1,23,456.00"""
    v = round(float(x or 0) + 1e-9, 2)
    neg = v < 0; v = abs(v)
    whole, dec = f"{v:.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        whole = head + "," + tail
    return ("-" if neg else "") + whole + "." + dec

_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve",
         "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]
def _w99(n):
    return _ONES[n] if n < 20 else (_TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else ""))
def _w999(n):
    h, r = divmod(n, 100)
    return ((_ONES[h] + " Hundred" + (" " if r else "")) if h else "") + (_w99(r) if r else "")
def words_in(n):
    n = int(n)
    if n == 0:
        return "Zero"
    out = []
    for div, name in ((10 ** 7, "Crore"), (10 ** 5, "Lakh"), (1000, "Thousand")):
        q, n = divmod(n, div)
        if q:
            out.append((words_in(q) if q > 99 else _w99(q)) + " " + name)
    if n:
        out.append(_w999(n))
    return " ".join(out)
def amount_words(x):
    v = round(float(x or 0) + 1e-9, 2)
    r, p = int(v), int(round((v - int(v)) * 100))
    return "INR " + words_in(r) + (f" and {words_in(p)} paise" if p else "") + " Only"

def tax_calc(b):
    """(rate, igst?, taxable, half/igst amount, total tax, grand total)"""
    mode = tax_mode(b.get("tax")); rate = TAX_RATE.get(mode, 0)
    taxable = num(b.get("amount"))
    comp = state_of(cfg("GSTIN"), "27")[0] or "27"
    buyer = b.get("buyer_state") or comp
    igst = buyer != comp
    tax = round(taxable * rate / 100, 2)
    grand = taxable + (tax if mode.startswith("FCM") else 0)
    return rate, igst, taxable, tax, grand

def fmt_d(x):
    try:
        return dt.date.fromisoformat(str(x)).strftime("%d-%b-%y")
    except ValueError:
        return str(x or "")

# ---- chhoti key-value jagah (online: Supabase special row, laptop: settings) ----
def kv_get(key):
    sb = _sb()
    if sb:
        import requests
        r = requests.get(sb[0] + f"/rest/v1/{SB_TABLE}?select=data&lr_no=eq.{key}", headers=sb[1], timeout=20)
        _chk(r)
        rows = r.json()
        return rows[0]["data"] if rows else ""
    with db() as c:
        r = c.execute("select v from settings where k=?", (key,)).fetchone()
    return r[0] if r and r[0] else ""

def kv_set(key, val):
    sb = _sb()
    if sb:
        import requests
        h = dict(sb[1]); h["Prefer"] = "resolution=merge-duplicates"
        r = requests.post(sb[0] + "/rest/v1/" + SB_TABLE + "?on_conflict=lr_no", headers=h, timeout=20,
                          json={"lr_no": key, "data": val, "updated": "2000-01-01T00:00:00Z"})
        _chk(r)
        return
    with db() as c:
        c.execute("insert or replace into settings values(?,?)", (key, val))

PARTY_KEY = "__BILL_PARTIES__"
def bill_parties():
    try:
        return json.loads(kv_get(PARTY_KEY) or "{}")
    except Exception:
        return {}

def bill_party_save(name, addr, gstin, state, tax):
    if not str(name).strip():
        return
    p = bill_parties()
    rec = dict(p.get(_pkey(name), {}))
    rec.update({"name": str(name).strip(), "addr": addr, "gstin": str(gstin).strip().upper(), "state": state, "tax": tax})
    p[_pkey(name)] = rec
    kv_set(PARTY_KEY, json.dumps(p, ensure_ascii=False)); party_names.clear(); place_names.clear()

def bill_party_delete(name):
    p = bill_parties()
    if p.pop(_pkey(name), None) is not None:
        kv_set(PARTY_KEY, json.dumps(p, ensure_ascii=False)); party_names.clear(); place_names.clear()

def bill_numbers(skip_lr=None, rows=None):
    out = {}
    try:
        for x in (rows if rows is not None else lr_all(True)):
            b = x.get("bill") or {}
            if b.get("inv_no") and _norm_no(x["lr_no"]) != _norm_no(skip_lr):
                out[_norm_no(b["inv_no"])] = x["lr_no"]
    except Exception:
        pass
    return out

def next_bill_no():
    pre = cfg("BILL_PREFIX", "INV/")
    try:
        start = int(cfg("BILL_START", "1") or 1)
    except ValueError:
        start = 1
    best = None   # sabse bada (aakhri) bill number - prefix chahe jo ho
    for k in bill_numbers():
        m = re.search(r"(\d+)$", k)
        if m and (best is None or int(m.group(1)) > best[0]):
            best = (int(m.group(1)), k[:m.start()], len(m.group(1)))
    if best is None or best[0] < start:
        return f"{pre}{start}"
    n, p, w = best   # jaise aakhri 234 tha to 235 (aage ke 0 bhi wahi rahenge: 009 -> 010)
    return f"{p}{str(n + 1).zfill(w)}"

def lr_line(d):
    """Ek LR se bill ki ek line: LR no, description, quantity, amount."""
    qty = "1 Fixed"
    if d.get("wunit") in ("MT", "KG"):
        m = re.search(r"\d[\d,]*(?:\.\d+)?", str(d.get("weight") or ""))
        if m:
            qty = f"{m.group(0)} {d['wunit']}"
    descr = f"{d.get('consignor', '')} {d.get('frm', '')} TO {d.get('consignee', '')} {d.get('to', '')}"
    wc = lr_totals(d)["oc"]
    if wc:
        descr += f" (OTHER CHARGES RS {inr(wc)} INCLUDED)"
    amt = num(d.get("freight")) + wc
    return {"lr_no": str(d.get("lr_no", "")), "descr": re.sub(r"\s+", " ", descr).strip().upper(), "qty": qty,
            "rate": str(d.get("rate", "") or ""),
            "runit": d.get("runit") if (d.get("runit") in ("MT", "KG", "FIXED") and num(d.get("rate"))) else (d.get("wunit") if d.get("wunit") in ("MT", "KG") else "FIXED"),
            "amount": f"{amt:.2f}".rstrip("0").rstrip(".") if amt else ""}

RATE_UNITS = {"MT": "Per MT", "KG": "Per KG", "FIXED": "Fixed"}

def rate_txt(x):
    """Bill par rate: jaise '850.00/MT' ya '2.50/KG'; rate na ho to khaali."""
    r = num(x.get("rate"))
    if not r:
        return ""
    u = str(x.get("runit") or "").upper()
    return inr(r) + (f"/{u}" if u in ("MT", "KG") else "")

def rate_amount(qty, rate, unit):
    """Quantity x Rate (MT/KG badal kar). Fixed ho to rate hi amount. Na bane to None."""
    r = num(rate)
    if not r:
        return None
    unit = str(unit or "").upper()
    if unit == "FIXED":
        return round(r, 2)
    m = re.match(r"\s*([\d,]*\.?\d+)\s*([A-Za-z]*)", str(qty or ""))
    if not m:
        return None
    q = float(m.group(1).replace(",", "")); qu = m.group(2).upper()
    if qu == "MT" and unit == "KG":
        q *= 1000
    elif qu == "KG" and unit == "MT":
        q /= 1000
    return round(q * r, 2)

def bill_lines(d, b):
    """Bill ki saari lines (purane ek-LR wale bill ke liye bhi)."""
    ls = [x for x in (b.get("lines") or []) if isinstance(x, dict)]
    if ls:
        return ls
    return [{"lr_no": str(d.get("lr_no", "")), "descr": b.get("descr", ""), "qty": b.get("qty", ""),
             "rate": b.get("rate", ""), "runit": b.get("runit", ""), "amount": b.get("amount", "")}]

def qty_total(lines):
    """Sab line ka unit ek ho to jod (jaise 3 Fixed), warna khaali."""
    tot, unit = 0.0, None
    for ln in lines:
        m = re.match(r"\s*([\d,]*\.?\d+)\s*(.*)$", str(ln.get("qty", "") or ""))
        if not m:
            return ""
        u = m.group(2).strip().upper()
        if unit is None:
            unit = u
        elif u != unit:
            return ""
        tot += float(m.group(1).replace(",", ""))
    if unit is None:
        return ""
    u0 = next((re.match(r"\s*[\d,.]+\s*(.*)$", str(l.get("qty"))).group(1).strip() for l in lines), unit)
    return f"{tot:g} {u0}"

def _bill_defaults_lr(d):
    """LR se bill ke shuru ke details."""
    ln = lr_line(d)
    qty, descr = ln["qty"], ln["descr"]
    return {"lines": [ln], "lrs": [str(d.get("lr_no", ""))], "inv_no": next_bill_no(), "inv_date": str(dt.date.today()), "bill_to": "Consignor",
            "buyer": d.get("consignor", ""), "ship_same": True, "shipto": d.get("consignee", ""),
            "dn": d.get("lr_no", ""), "dn_date": str(d.get("date", "")), "disp_doc": d.get("lr_no", ""),
            "through": "BY TRUCK", "dest": d.get("to", ""), "vehicle": d.get("truck", ""),
            "ref": "", "order": "", "other": "", "lading": "", "remarks": "",
            "descr": descr, "hsn": "996791", "qty": qty,
            "amount": ln["amount"], "sign": True}

def bill_defaults(d, *a, **k):
    """LR se bill ke shuru ke details (bina LR ho to sab khaali)."""
    b = _bill_defaults_lr(d, *a, **k)
    if is_nolr(d):
        if str(b.get("inv_no", "")).startswith(NOLR_PRE):   # bill no. LR no. se banta tha - bina LR mein naya number
            try:
                _u = {str((x.get("bill") or {}).get("inv_no", "")).strip().upper() for x in lr_all(True)}
            except Exception:
                _u = set()
            _n = 1
            while f"B-{_n}" in _u:
                _n += 1
            b["inv_no"] = f"B-{_n}"
        for k_ in ("buyer", "shipto", "dn", "disp_doc", "through", "dest", "vehicle", "descr", "qty", "amount", "rate", "lading"):
            if k_ in b:
                b[k_] = ""
        if "bill_to" in b:
            b["bill_to"] = "Doosri party"
        b["lines"] = [{"lr_no": d["lr_no"], "descr": "", "qty": "", "rate": "", "runit": "FIXED", "amount": ""}]
        b["lrs"] = [d["lr_no"]]
    return b

BANK_FIELDS = [("BANK_HOLDER", "A/c Holder (bank khate ka naam)", ""),
               ("BANK_NAME", "Bank ka naam (bill par chhapega, khaali = nahi)", ""),
               ("BANK_AC", "Bank A/c No.", ""),
               ("BANK_BRANCH", "Bank Branch ka address", ""),
               ("BANK_IFSC", "IFS Code", "")]

def bank_details():
    return [(lab, cfg(k, dflt).strip()) for (k, _l, dflt), lab in zip(BANK_FIELDS, ("A/c Holder", "Bank Name", "A/c No.", "Branch", "IFS Code"))
            if cfg(k, dflt).strip()]

# ---- Bill ka QR: scan karne par yahi bill khulta hai (LR wale QR jaisa) ----
_BF = ["inv_no", "inv_date", "buyer", "buyer_addr", "buyer_gstin", "buyer_state", "ship_same", "shipto", "ship_addr",
       "ship_gstin", "ship_state", "dn", "dn_date", "disp_doc", "through", "dest", "vehicle", "ref", "order", "other",
       "lading", "descr", "hsn", "qty", "amount", "tax", "sign", "rate", "runit"]

def bill_token(d, b, addr_max=None):
    vals = []
    for k in _BF:
        v = b.get(k, "")
        if k in ("ship_same", "sign"):
            v = "1" if v in (True, "1", None) or (k == "ship_same" and v == "") else "0"
        v = _clean(v)
        if addr_max and k in ("buyer_addr", "ship_addr"):
            v = v[:addr_max]
        vals.append(v)
    ls = b.get("lines") or []
    if len(ls) > 1:   # kai LR wala bill: lines bhi (description chhoti)
        vals.append("\x1e".join("\x1d".join(_clean(x.get(k, ""))[:70 if k == "descr" else 40] for k in ("lr_no", "descr", "qty", "amount", "rate", "runit")) for x in ls))
    raw = ("\x1f".join([_clean(d.get("lr_no", ""))] + vals)).encode("utf-8")
    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    comp = co.compress(raw) + co.flush()
    sig = hmac.new(_qr_secret() + b"/bill", comp, hashlib.sha256).digest()[:6]
    return base64.urlsafe_b64encode(sig + comp).decode().rstrip("=")

def bill_from_token(tok):
    raw = base64.urlsafe_b64decode(tok + "=" * (-len(tok) % 4))
    sig, comp = raw[:6], raw[6:]
    if not hmac.compare_digest(sig, hmac.new(_qr_secret() + b"/bill", comp, hashlib.sha256).digest()[:6]):
        raise ValueError("signature galat")
    p = zlib.decompressobj(-15).decompress(comp, 20000).decode("utf-8").split("\x1f")
    d = {"lr_no": p[0]}
    b = {k: (p[i + 1] if i + 1 < len(p) else "") for i, k in enumerate(_BF)}
    b["ship_same"] = b["ship_same"] != "0"; b["sign"] = b["sign"] != "0"
    if len(p) > len(_BF) + 1 and p[len(_BF) + 1]:
        b["lines"] = [dict(zip(("lr_no", "descr", "qty", "amount", "rate", "runit"), x.split("\x1d"))) for x in p[len(_BF) + 1].split("\x1e")]
    return d, b

def bill_qr_payload(d, b):
    """APP_URL ho to bill kholne ka link, warna bill ki details ka text."""
    base = app_url()
    if len(b.get("lrs") or []) > 12:   # bahut LR: chhota QR, isliye link ki jagah chhota text
        base = ""
    if base:
        url = base + "/?bill=" + bill_token(d, b)
        if len(url) > 420:   # QR chhota aur aasaani se scan hone layak rahe
            url = base + "/?bill=" + bill_token(d, b, addr_max=60)
        if len(url) > 560:   # bahut saari LR: link ki jagah details ka text (QR saaf scan ho)
            base = ""
        if base:
            return url
    rate, igst, taxable, tax, grand = tax_calc(b)
    rows = [("Invoice", b.get("inv_no")), ("Date", fmt_d(b.get("inv_date"))), ("Party", b.get("buyer")),
            ("GSTIN", b.get("buyer_gstin")),
            ("LR", (lambda l: ", ".join(l) if len(l) <= 5 else f"{l[0]} ... {l[-1]} ({len(l)} LR)")([x for x in (lr_show(x) for x in (b.get("lrs") or [d.get("lr_no", "")])) if x])),
            ("Truck", b.get("vehicle") if len(b.get("lrs") or []) <= 5 else ""),
            ("Amount", "Rs " + inr(grand)), ("From", cfg("COMPANY_NAME"))]
    return "\n".join(f"{k}: {v}" for k, v in rows if v)

def bill_pdf_name(d, b):
    s = re.sub(r"[^A-Za-z0-9 ._-]+", " ", f"Bill {b.get('inv_no', '')} {b.get('buyer', '')}" + (f" LR {d.get('lr_no', '')}" if lr_show(d.get("lr_no")) else ""))
    return re.sub(r"\s+", "_", s.strip())[:120] + ".pdf"

def bill_save_problem(d, b):
    """Bill save kyun nahi ho sakta (khaali = sab theek)."""
    if not str(b.get("inv_no", "")).strip():
        return "Invoice No zaroori hai."
    if not str(b.get("buyer", "")).strip():
        return "Buyer (Bill to) ka naam zaroori hai."
    used = bill_numbers(skip_lr=d["lr_no"])
    if _norm_no(b["inv_no"]) in used:
        return f"Invoice No {b['inv_no']} pehle se LR {used[_norm_no(b['inv_no'])]} ke bill mein hai. Naya number daalein."
    return ""

def save_bill_print_cb(d, b):
    if save_bill(d, b):
        st.session_state["do_print_bill"] = True

def save_bill(d, b, auto=False):
    """Bill ko usi LR ke saath save karta hai, aur party ke details yaad rakhta hai."""
    ss = st.session_state
    if not str(b.get("inv_no", "")).strip():
        ss["bmsg"] = ("error", "Invoice No zaroori hai."); return False
    if not str(b.get("buyer", "")).strip():
        ss["bmsg"] = ("error", "Buyer (Bill to) ka naam zaroori hai."); return False
    used = bill_numbers(skip_lr=d["lr_no"])
    if _norm_no(b["inv_no"]) in used:
        ss["bmsg"] = ("error", f"Invoice No {b['inv_no']} pehle se LR {used[_norm_no(b['inv_no'])]} ke bill mein hai. Bill save nahi hua.")
        return False
    try:
        lrs = [x for x in (b.get("lrs") or [d["lr_no"]]) if x]
        prev = ((lr_get(d["lr_no"]) or {}).get("bill") or {}).get("lrs") or []
        for o in lrs[1:]:   # pakka karo ki ye LR kisi aur bill mein na ho
            od = lr_get(o) or {}
            bi = od.get("billed_in") or {}
            if od.get("bill") or (bi and _norm_no(bi.get("lr")) != _norm_no(d["lr_no"])):
                ss["bmsg"] = ("error", f"LR {o} pehle se doosre bill ({(od.get('bill') or bi).get('inv_no')}) mein hai. Bill save nahi hua.")
                return False
        nd = dict(d); nd["bill"] = b; nd["billed_in"] = None
        lr_save(nd)
        for o in lrs[1:]:
            od = lr_get(o)
            if od:
                od = dict(od); od["billed_in"] = {"inv_no": b["inv_no"], "lr": d["lr_no"]}; lr_save(od)
        for o in prev:   # bill se hatai gayi LR ka link hatao
            if o not in lrs and _norm_no(o) != _norm_no(d["lr_no"]):
                od = lr_get(o)
                if od and od.get("billed_in"):
                    od = dict(od); od["billed_in"] = None; lr_save(od)
        bill_party_save(b["buyer"], b.get("buyer_addr", ""), b.get("buyer_gstin", ""), b.get("buyer_state", ""), b.get("tax", "NONE"))
        if not b.get("ship_same", True):
            old = bill_parties().get(_pkey(b.get("shipto", "")), {})
            bill_party_save(b.get("shipto", ""), b.get("ship_addr", ""), b.get("ship_gstin", ""), b.get("ship_state", ""), old.get("tax", "NONE"))
        ss["bmsg"] = ("success", f"Bill {b['inv_no']} " + ("(bina LR)" if is_nolr(d) else f"(LR {', '.join(lrs)})") + " save ho gaya.")
        if is_nolr(d):
            ss["_nolr_next"] = d["lr_no"]; ss.pop("b_nolr_new", None)   # agli baar yahi bill chuna rahe
        return True
    except Exception as e:
        ss["bmsg"] = ("error", f"Bill save nahi hua: {e}")
        return False

def open_bill_cb(lr_no):
    bi = (lr_get(lr_no) or {}).get("billed_in") or {}
    if bi.get("lr"):
        lr_no = bi["lr"]   # ye LR kisi aur LR ke bill mein hai - wahi bill kholo
    st.session_state["bill_lr"] = lr_no
    st.session_state["b_for"] = None
    st.session_state["page"] = "🧾 Bill"

def bill_from_form_cb(d):
    """Naya LR page se: LR save karke uska bill kholo."""
    ss = st.session_state
    if not (_norm_no(d.get("lr_no")) in lr_numbers() and _norm_no(ss.get("edit_lr")) == _norm_no(d.get("lr_no"))):
        if not save_current(d):
            return
    open_bill_cb(d["lr_no"])

def _fill_party(prefix):
    """Party ka naam badla to uske yaad rakhe hue address/GSTIN/tax bhar do."""
    ss = st.session_state
    nm = _pkey(ss.get(f"b_{prefix}", ""))
    p = bill_parties().get(nm)
    if p:
        if p.get("name"):
            ss[f"b_{prefix}" if prefix == "buyer" else "b_shipto"] = p["name"]   # Parties list wala sahi naam
        ss[f"b_{prefix}_addr"] = p.get("addr", ""); ss[f"b_{prefix}_gstin"] = p.get("gstin", "")
        if p.get("state") in GST_STATES:
            ss[f"b_{prefix}_state"] = p["state"]
        if prefix == "buyer" and p.get("tax"):
            ss["b_tax"] = tax_mode(p["tax"])

def _lr_gst_into(prefix, gstin, addr=""):
    """LR mein bhara GSTIN bill mein lagao (state bhi usi se)."""
    g = str(gstin or "").strip().upper()
    if g:
        ss = st.session_state
        ss[f"b_{prefix}_gstin"] = g
        code = state_of(g)[0]
        if code in GST_STATES:
            ss[f"b_{prefix}_state"] = code
    if str(addr or "").strip():
        st.session_state[f"b_{prefix}_addr"] = str(addr).strip()

def _bill_to_cb(d):
    ss = st.session_state
    ch = ss.get("b_bill_to")
    if ch == "Consignor":
        ss["b_buyer"] = d.get("consignor", "")
    elif ch == "Consignee":
        ss["b_buyer"] = d.get("consignee", "")
    if ch not in ("Consignor", "Consignee"):   # teesri party: naam khud likhein (ya saved party chunein)
        for k_ in ("b_buyer", "b_buyer_addr", "b_buyer_gstin"):
            ss[k_] = ""
        ss["b_tp_pick"] = None
    _fill_party("buyer")
    if ch in ("Consignor", "Consignee"):
        _lr_gst_into("buyer", d.get(ch.lower() + "_gst"), d.get(ch.lower() + "_addr"))

def _set_line_state(x):
    ss = st.session_state; k = str(x.get("lr_no", ""))
    ss[f"bl_d_{k}"] = str(x.get("descr", "") or ""); ss[f"bl_q_{k}"] = str(x.get("qty", "") or "")
    ss[f"bl_a_{k}"] = str(x.get("amount", "") or "")
    ss[f"bl_r_{k}"] = str(x.get("rate", "") or "")
    u = str(x.get("runit") or "").upper()
    if u not in RATE_UNITS:
        m = re.search(r"(MT|KG)\b", str(x.get("qty", "")).upper())
        u = m.group(1) if m else "FIXED"
    ss[f"bl_u_{k}"] = u

def _rate_cb(k):
    """Rate / unit / quantity badla to Amount apne aap: Quantity x Rate."""
    ss = st.session_state
    a = rate_amount(ss.get(f"bl_q_{k}"), ss.get(f"bl_r_{k}"), ss.get(f"bl_u_{k}"))
    if a is not None:
        if "OTHER CHARGES" in str(ss.get(f"bl_d_{k}", "")).upper():   # LR ke other charges amount mein jude rahein
            a += lr_totals(lr_get(k) or {})["oc"]
        ss[f"bl_a_{k}"] = f"{a:.2f}".rstrip("0").rstrip(".")

def _more_cb(d, byno):
    """Bill mein LR jodi/hatayi: nayi LR ki line bharo, dispatch details sab LR se."""
    ss = st.session_state
    lrs = [d["lr_no"]] + [x for x in ss.get("b_more", []) if x in byno]
    for k in lrs:
        if f"bl_d_{k}" not in ss:
            _set_line_state(lr_line(byno[k]))
    uniq = lambda vals: ", ".join(dict.fromkeys(v for v in vals if v))
    ss["b_dn"] = ss["b_disp_doc"] = ", ".join(lrs)
    ss["b_vehicle"] = uniq(byno[k].get("truck", "") for k in lrs)
    ss["b_dest"] = uniq(byno[k].get("to", "") for k in lrs)

def _load_bill_state(d):
    ss = st.session_state
    for k_ in [k_ for k_ in list(ss.keys()) if str(k_).startswith(("bl_d_", "bl_q_", "bl_a_", "bl_r_", "bl_u_", "bl_show_"))]:
        del ss[k_]   # pichhle bill ki lines saaf
    b = dict(bill_defaults(d)); b.update(d.get("bill") or {})
    comp = state_of(cfg("GSTIN"), "27")[0] or "27"
    for k in ("inv_no", "bill_to", "buyer", "shipto", "dn", "disp_doc", "through", "dest", "vehicle",
              "ref", "order", "other", "lading", "descr", "hsn", "qty", "amount", "remarks"):
        ss["b_" + k] = str(b.get(k, "") or "")
    for k, dflt in (("inv_date", dt.date.today()), ("dn_date", None)):
        try:
            ss["b_" + k] = dt.date.fromisoformat(str(b.get(k)))
        except ValueError:
            ss["b_" + k] = dflt or dt.date.today()
    ss["b_ship_same"] = bool(b.get("ship_same", True)); ss["b_sign"] = bool(b.get("sign", True))
    if ss["b_bill_to"] not in ("Consignor", "Consignee", "Doosri party"):
        ss["b_bill_to"] = "Consignor"
    for pre in ("buyer", "ship"):
        src = "buyer" if pre == "buyer" else "ship"
        ss[f"b_{pre}_addr"] = str(b.get(f"{src}_addr", "") or "")
        ss[f"b_{pre}_gstin"] = str(b.get(f"{src}_gstin", "") or "")
        ss[f"b_{pre}_state"] = b.get(f"{src}_state") if b.get(f"{src}_state") in GST_STATES else comp
    ss["b_tax"] = tax_mode(b.get("tax"))
    ls = bill_lines(d, b)
    ss["b_more"] = [str(x.get("lr_no")) for x in ls[1:] if x.get("lr_no")]
    for x in ls:
        _set_line_state(x)
    if not d.get("bill"):   # naya bill: party master se details, GSTIN LR se
        _fill_party("buyer")
        if ss["b_bill_to"] in ("Consignor", "Consignee"):
            _lr_gst_into("buyer", d.get(ss["b_bill_to"].lower() + "_gst"), d.get(ss["b_bill_to"].lower() + "_addr"))
        p = bill_parties().get(_pkey(ss["b_shipto"]))
        if p:
            ss["b_ship_addr"] = p.get("addr", ""); ss["b_ship_gstin"] = p.get("gstin", "")
            if p.get("state") in GST_STATES:
                ss["b_ship_state"] = p["state"]
        _lr_gst_into("ship", d.get("consignee_gst"), d.get("consignee_addr"))
    ss["b_for"] = d["lr_no"]

def _gst_state_cb(prefix):
    ss = st.session_state
    g = str(ss.get(f"b_{prefix}_gstin", "")).strip().upper()
    ss[f"b_{prefix}_gstin"] = g
    code = state_of(g)[0]
    if code in GST_STATES:
        ss[f"b_{prefix}_state"] = code

def _tp_pick_cb():
    """Teesri party: saved party chuni to naam/address/GSTIN bhar do."""
    ss = st.session_state
    if ss.get("b_tp_pick"):
        ss["b_buyer"] = ss["b_tp_pick"]; _fill_party("buyer")

def _pn_list():
    try:
        return sorted({(p.get("name") or "").strip() for p in bill_parties().values() if (p.get("name") or "").strip()}, key=str.upper)
    except Exception:
        return []

B_MODE_LR, B_MODE_NOLR = "🚚 LR se bill", "📝 Bina LR ka bill (sirf Invoice)"

def _nolr_new_cb():
    st.session_state["b_nolr_new"] = NOLR_PRE + dt.datetime.now().strftime("%Y%m%d%H%M%S%f")
    st.session_state["b_nolr_pick"] = "__new__"; st.session_state["b_for"] = None

def bill_page():
    ss = st.session_state
    try:
        rows_all = lr_all(True)
    except Exception as e:
        st.error(f"Saved LR nahi mil paye: {e}"); return
    nl = {r["lr_no"]: r for r in rows_all if is_nolr(r)}
    if ss.get("bill_lr") in nl:   # Saved Bills se bina LR wala bill khola
        ss["b_mode"] = B_MODE_NOLR; ss["b_nolr_pick"] = ss["bill_lr"]; ss["bill_lr"] = None; ss["b_for"] = None
    st.radio("Bill kaise banayein?", [B_MODE_LR, B_MODE_NOLR], key="b_mode", horizontal=True,
             help="Kuch party ko LR nahi chahiye, sirf invoice - unke liye 'Bina LR ka bill' chunein.")
    if ss.get("b_mode") == B_MODE_NOLR:
        return _nolr_bill_page(nl)
    rows = [r for r in rows_all if not is_nolr(r)]
    if not rows:
        st.info("Pehle LR save karein, phir uska bill yahan banega. Bina LR ka bill banana ho to upar '📝 Bina LR ka bill' chunein."); return
    nos = [r["lr_no"] for r in rows]
    want = ss.get("bill_lr")
    if want in nos:
        ss["b_pick"] = want; ss["bill_lr"] = None
    if ss.get("b_pick") not in nos:
        ss["b_pick"] = nos[0]
    byno = {r["lr_no"]: r for r in rows}
    st.selectbox("Kis LR ka bill?", nos, key="b_pick",
                 format_func=lambda n: f"{n} | {byno[n]['consignor']} → {byno[n]['consignee']} | Rs {byno[n]['freight']}"
                                       + ("  ✅ Bill: " + str(byno[n]['bill'].get('inv_no')) if byno[n].get('bill') else "")
                                       + ("  🔗 Bill: " + str(byno[n]['billed_in'].get('inv_no')) if byno[n].get('billed_in') else ""))
    d = byno[ss["b_pick"]]
    bi = d.get("billed_in") or {}
    if bi.get("lr") in byno:
        st.info(f"LR {d['lr_no']} pehle se bill {bi.get('inv_no')} mein hai (LR {bi['lr']} ke saath).")
        st.button(f"🧾 Bill {bi.get('inv_no')} kholein", type="primary", on_click=open_bill_cb, args=(bi["lr"],))
        return
    _bill_body(d, rows, byno)

def _nolr_bill_page(nl):
    """Bina LR ka bill: party aur lines khud bharein."""
    ss = st.session_state
    opts = ["__new__"] + sorted(nl, key=lambda k: str((nl[k].get("bill") or {}).get("inv_date", "")), reverse=True)
    if ss.get("_nolr_next") in opts:   # abhi save hua bill hi chuna rahe
        ss["b_nolr_pick"] = ss.pop("_nolr_next")
    if ss.get("b_nolr_pick") not in opts:
        ss["b_nolr_pick"] = "__new__"
    if ss["b_nolr_pick"] == "__new__" and not ss.get("b_nolr_new"):
        ss["b_nolr_new"] = NOLR_PRE + dt.datetime.now().strftime("%Y%m%d%H%M%S%f")
    def _lab(k):
        if k == "__new__":
            return "➕ Naya bill (bina LR)"
        b_ = nl[k].get("bill") or {}
        return f"{b_.get('inv_no', '')} | {b_.get('buyer', '')} | {b_.get('inv_date', '')}"
    c1, c2 = st.columns([3, 1])
    c1.selectbox("Kaunsa bill?", opts, key="b_nolr_pick", format_func=_lab)
    c2.button("➕ Naya", use_container_width=True, on_click=_nolr_new_cb, key="b_nolr_newbtn")
    k = ss["b_nolr_pick"]
    if k == "__new__":
        d = {kk: "" for kk in KEYS}
        d.update({"lr_no": ss["b_nolr_new"], "no_lr": True, "items": [], "date": str(dt.date.today()), "sign": True})
    else:
        d = nl[k]
    _bill_body(d, [], {d["lr_no"]: d})

def _bill_body(d, rows, byno):
    ss = st.session_state
    nolr = is_nolr(d)
    if ss.get("b_for") != d["lr_no"] or "b_inv_no" not in ss:   # doosre page se laute to bhi bill dobara bharo
        _load_bill_state(d)
    if d.get("bill"):
        st.caption(f"Is LR ka bill {d['bill'].get('inv_no')} pehle se bana hai - badlaav karke dobara save/download kar sakte hain.")
    # kai LR ka ek bill: wahi LR jinka apna bill nahi hai aur jo kisi aur bill mein nahi judi
    def _free(r):
        if r["lr_no"] == d["lr_no"] or r.get("bill"):
            return False
        bi_ = r.get("billed_in") or {}
        return not bi_ or _norm_no(bi_.get("lr")) == _norm_no(d["lr_no"])
    free = [] if nolr else [r["lr_no"] for r in rows if _free(r)]
    ss["b_more"] = [x for x in ss.get("b_more", []) if x in free]
    st.multiselect("➕ Is bill mein aur LR jodein (ek se zyada LR ka ek bill)", free, key="b_more", on_change=_more_cb, args=(d, byno),
                   format_func=lambda n: f"{n} | {fmt_d(byno[n]['date'])} | {byno[n]['consignor']} → {byno[n]['consignee']} | Rs {byno[n]['freight']}")
    lrs = [d["lr_no"]] + list(ss.get("b_more", []))
    for k in lrs:
        if f"bl_d_{k}" not in ss:
            _set_line_state(lr_line(byno[k]))

    c1, c2 = st.columns(2)
    c1.text_input("Invoice No.", key="b_inv_no")
    c2.date_input("Bill Date", key="b_inv_date", format="DD-MM-YYYY")
    used = bill_numbers(skip_lr=d["lr_no"], rows=rows)
    if _norm_no(ss["b_inv_no"]) in used:
        st.warning(f"⚠️ Invoice No {ss['b_inv_no']} pehle se LR {used[_norm_no(ss['b_inv_no'])]} ke bill mein hai! Doosra number daalein.")

    st.markdown("**Buyer (Bill to)**")
    if nolr:
        ss["b_bill_to"] = 'Doosri party'
    else:
        st.radio("Bill kiske naam?", ["Consignor", "Consignee", "Doosri party"], key="b_bill_to", format_func=lambda o: "Teesri party (naam likhein)" if o in ("Doosri party", "Third Party") else o, horizontal=True,
                 on_change=_bill_to_cb, args=(d,))
    if st.session_state.get("b_bill_to") in ("Doosri party", "Third Party") and _pn_list():
        st.selectbox("📋 Saved party chunein (ya neeche naya naam likhein)", _pn_list(), index=None, key="b_tp_pick",
                     placeholder="Naam type karke dhoondhein", on_change=_tp_pick_cb)
    st.text_input("Party ka naam", key="b_buyer", on_change=_fill_party, args=("buyer",))
    st.text_area("Address", key="b_buyer_addr", height=80, placeholder="Address (har line alag)")
    g1, g2 = st.columns(2)
    g1.text_input("GSTIN", key="b_buyer_gstin", on_change=_gst_state_cb, args=("buyer",))
    g2.selectbox("State", list(GST_STATES), key="b_buyer_state", format_func=lambda k: f"{GST_STATES[k]} ({k})")

    st.checkbox("Consignee (Ship to) bhi yahi party hai", key="b_ship_same")
    if not ss["b_ship_same"]:
        st.markdown("**Consignee (Ship to)**")
        st.text_input("Ship to - naam", key="b_shipto", on_change=_fill_party, args=("ship",))
        st.text_area("Ship to - address", key="b_ship_addr", height=80)
        s1, s2 = st.columns(2)
        s1.text_input("Ship to - GSTIN", key="b_ship_gstin", on_change=_gst_state_cb, args=("ship",))
        s2.selectbox("Ship to - State", list(GST_STATES), key="b_ship_state", format_func=lambda k: f"{GST_STATES[k]} ({k})")

    st.markdown(f"**Bill ki lines** ({len(lrs)} LR)")
    for i, k in enumerate(lrs):
        if f"bl_u_{k}" not in ss:
            ss[f"bl_u_{k}"] = "FIXED"
        l0, l2, l4, l5, l3 = st.columns([1.1, 1.2, 1.1, 1.1, 1.3])
        l0.text_input("LR No." if not nolr else "Line", value=k if not nolr else str(i + 1), disabled=True, key=f"bl_show_{k}")
        l2.text_input("Quantity", key=f"bl_q_{k}", on_change=_rate_cb, args=(k,))
        l4.text_input("Rate Rs.", key=f"bl_r_{k}", on_change=_rate_cb, args=(k,), placeholder="jaise 850",
                      help="Rate daalte hi Amount apne aap ban jaata hai (Quantity x Rate). Amount haath se bhi badal sakte hain.")
        l5.selectbox("Rate kis par", list(RATE_UNITS), key=f"bl_u_{k}", format_func=RATE_UNITS.get, on_change=_rate_cb, args=(k,))
        l3.text_input("Amount Rs.", key=f"bl_a_{k}")
        st.text_area(f"Description (LR {k})" if not nolr else "Description (kya kaam / saamaan, kahan se kahan)", key=f"bl_d_{k}", height=72)
    st.text_input("HSN/SAC", key="b_hsn")
    st.text_input("Remarks (bill par chhapega, na ho to khaali)", key="b_remarks")
    st.radio("GST", list(TAX_OPTS), key="b_tax", format_func=lambda k: TAX_OPTS[k], horizontal=True,
             help="GST: bill par RCM 5% ki tax table chhapegi (total mein nahi judta). Non GST: tax ka kuch nahi chhapega.")

    with st.expander("Dispatch details (LR se apne aap bhare hain)"):
        e1, e2 = st.columns(2)
        e1.text_input("Delivery Note", key="b_dn"); e2.date_input("Delivery Note Date", key="b_dn_date", format="DD-MM-YYYY")
        e1.text_input("Dispatch Doc No.", key="b_disp_doc"); e2.text_input("Dispatched through", key="b_through")
        e1.text_input("Destination", key="b_dest"); e2.text_input("Motor Vehicle No.", key="b_vehicle")
        e1.text_input("Reference No. & Date", key="b_ref"); e2.text_input("Other References", key="b_other")
        e1.text_input("Buyer's Order No.", key="b_order"); e2.text_input("Bill of Lading/LR-RR No.", key="b_lading")
    st.checkbox("✍️ Digital signature lagayein", key="b_sign")

    b = {k: ss["b_" + k] for k in ("inv_no", "bill_to", "buyer", "buyer_addr", "buyer_gstin", "buyer_state", "ship_same",
                                    "shipto", "ship_addr", "ship_gstin", "ship_state", "dn", "disp_doc", "through", "dest",
                                    "vehicle", "ref", "order", "other", "lading", "hsn", "tax", "sign", "remarks")}
    b["lines"] = [{"lr_no": k, "descr": re.sub(r"\s*\n\s*", " ", str(ss.get(f"bl_d_{k}", ""))).strip(), "qty": str(ss.get(f"bl_q_{k}", "")).strip(),
                   "rate": str(ss.get(f"bl_r_{k}", "")).strip(), "runit": ss.get(f"bl_u_{k}", "FIXED"),
                   "amount": str(ss.get(f"bl_a_{k}", "")).strip()} for k in lrs]
    b["rate"], b["runit"] = b["lines"][0]["rate"], b["lines"][0]["runit"]
    b["lrs"] = lrs
    b["descr"] = b["lines"][0]["descr"]
    b["qty"] = b["lines"][0]["qty"] if len(lrs) == 1 else qty_total(b["lines"])
    tot_ = round(sum(num(x["amount"]) for x in b["lines"]), 2)
    b["amount"] = f"{tot_:g}" if tot_ else ""
    b["inv_no"] = str(b["inv_no"]).strip()
    b["inv_date"] = str(ss["b_inv_date"]); b["dn_date"] = str(ss["b_dn_date"])
    rate, igst, taxable, tax, grand = tax_calc(b)
    msg = f"**Taxable: Rs {inr(taxable)}**"
    if b["tax"] != "NONE":
        msg += f"  |  {'IGST' if igst else 'CGST+SGST'} {rate:g}%: Rs {inr(tax)}" + ("  (RCM - total mein nahi juda)" if b["tax"].startswith("RCM") else "")
    st.write(msg + f"  |  **Bill Total: Rs {inr(grand)}**")

    pdf = make_bill_pdf(d, b)
    bprob = bill_save_problem(d, b)
    if bprob:
        st.warning("⚠️ " + bprob + "  (Save hone ke baad hi PDF / Print milega.)")
    k1, k2 = st.columns(2)
    k1.button("💾 Save + 🧾 Bill PDF", use_container_width=True, type="primary", disabled=bool(bprob), key='dfr2110', on_click=_defer_cb, args=('dfr2110',))
    _run_defer('dfr2110', save_bill, (d, b, True), dl=(pdf, bill_pdf_name(d, b)))
    k2.button("💾 Save + 🖨️ Print", use_container_width=True, disabled=bool(bprob), key='dfr2112', on_click=_defer_cb, args=('dfr2112',))
    _run_defer('dfr2112', save_bill_print_cb, (d, b))
    if ss.pop("do_print_bill", False):
        st.caption("Bill save ho gaya. Print window na khule (mobile par) to ye button dabayein:")
        print_button(pdf, "🖨️ Bill Print karein", "pbill", auto=True)
    if "bmsg" in ss:
        kind, txt = ss.pop("bmsg")
        getattr(st, kind)(txt)
    with st.expander("👁️ Bill ka preview"):
        try:
            st.image(pdf_to_png(pdf), use_container_width=True)
        except Exception as e:
            st.caption(f"Preview nahi bana: {e}")



# ---------- PARTIES: naam, GSTIN, address ek baar - LR aur Bill dono mein apne aap ----------
def _pt_load_cb():
    ss = st.session_state
    k = ss.get("pt_pick")
    p = bill_parties().get(k) if k and k != "__new__" else None
    ss["pt_name"] = (p or {}).get("name", ""); ss["pt_gstin"] = (p or {}).get("gstin", "")
    ss["pt_addr"] = (p or {}).get("addr", ""); ss["pt_tax"] = tax_mode((p or {}).get("tax"))

def _pt_save_cb():
    ss = st.session_state
    nm = str(ss.get("pt_name", "")).strip()
    g = re.sub(r"\s+", "", str(ss.get("pt_gstin", ""))).upper()
    if not nm:
        ss["ptmsg"] = ("error", "Party ka naam zaroori hai."); return
    if g and not GSTIN_RE.match(g):
        ss["ptmsg"] = ("error", f"GSTIN {g} sahi nahi lag raha (15 akshar, jaise 27AABCG7301E1Z1)."); return
    old = ss.get("pt_pick")
    try:
        if old and old not in ("__new__", _pkey(nm)):   # naam badla
            bill_party_delete(old)
        code = state_of(g)[0]
        prev = bill_parties().get(_pkey(nm), {})
        bill_party_save(nm, str(ss.get("pt_addr", "")).strip(), g, code if code in GST_STATES else prev.get("state", ""), ss.get("pt_tax", "NONE"))
        ss["ptmsg"] = ("success", f"Party '{nm}' save ho gayi. Ab LR aur Bill mein iska GSTIN/address apne aap aayega.")
        ss["pt_pick"] = _pkey(nm)
    except Exception as e:
        ss["ptmsg"] = ("error", f"Save nahi hua: {e}")


def parties_page():
    import pandas as pd
    ss = st.session_state
    st.subheader("🏢 Parties (Consignor / Consignee / Bill wali party)")
    st.caption("Party ka naam, GSTIN aur address yahan ek baar daalein. LR form mein naam likhte hi GSTIN, aur Bill mein address + GSTIN apne aap aa jaayega. "
               "LR ya Bill save karne par bhi party yahan apne aap jud jaati hai.")
    try:
        parties = bill_parties()
    except Exception as e:
        st.error(f"Parties nahi mil payi: {e}"); return
    keys = sorted(parties, key=lambda k: parties[k].get("name", k))
    q = st.text_input("🔍 Party dhoondhein", key="pt_q").strip().lower()
    shown = [k for k in keys if not q or q in (parties[k].get("name", "") + " " + parties[k].get("gstin", "")).lower()]
    if shown:
        pick_table(pd.DataFrame([{"Party": parties[k].get("name", k), "GSTIN": parties[k].get("gstin", ""),
                                    "State": GST_STATES.get(parties[k].get("state", ""), ""),
                                    "Address": str(parties[k].get("addr", "")).replace("\n", ", "),
                                    "Bill GST": TAX_OPTS.get(tax_mode(parties[k].get("tax")), "")} for k in shown]), [A_party(k) for k in shown], "tb1")
        st.caption(CLICK)
    st.write(f"**{len(keys)} party**")
    opts = ["__new__"] + keys
    if ss.get("pt_pick") not in opts:
        ss["pt_pick"] = "__new__"; _pt_load_cb()
    for k_ in ("pt_name", "pt_gstin", "pt_addr"):
        ss.setdefault(k_, "")
    ss.setdefault("pt_tax", "NONE")
    st.selectbox("Nayi party jodein ya purani badlein", opts, key="pt_pick", on_change=_pt_load_cb,
                 format_func=lambda k: "➕ Nayi party" if k == "__new__" else f"✏️ {parties[k].get('name', k)}")
    with st.form("pt_form"):
        a, b = st.columns(2)
        a.text_input("Party ka naam", key="pt_name")
        b.text_input("GSTIN", key="pt_gstin", placeholder="na ho to khaali")
        st.text_area("Address (bill par chhapega)", key="pt_addr", height=80)
        st.radio("Bill mein GST", list(TAX_OPTS), key="pt_tax", format_func=lambda k: TAX_OPTS[k], horizontal=True)
        st.form_submit_button("💾 Party save karein", type="primary", use_container_width=True, on_click=_pt_save_cb)
    if ss.get("pt_pick") not in (None, "__new__"):
        delete_ui("party", ss["pt_pick"], f"Party {parties[ss['pt_pick']].get('name', '')}")
    if "ptmsg" in ss:
        kind, txt = ss.pop("ptmsg"); getattr(st, kind)(txt)

# ---------- LR REGISTER (form se entry + software ki LR -> professional Excel) ----------
REG_KEY = "__LR_REGISTER__"

def reg_manual():
    try:
        return json.loads(kv_get(REG_KEY) or "[]")
    except Exception:
        return []

def reg_manual_save(rows):
    kv_set(REG_KEY, json.dumps(rows, ensure_ascii=False))

def reg_rows(include_saved=True):
    """Register ki saari lines: haath se jodi hui + software mein bani LR (ek LR do baar nahi)."""
    out, seen = [], set()
    if include_saved:
        try:
            for x in lr_all():
                out.append({"date": str(x.get("date", "")), "lr_no": x["lr_no"], "consignor": x.get("consignor", ""),
                            "consignee": x.get("consignee", ""), "frm": x.get("frm", ""), "to": x.get("to", ""),
                            "truck": x.get("truck", ""), "src": "Software"})
                seen.add(_norm_no(x["lr_no"]))
        except Exception:
            pass
    for i, m in enumerate(reg_manual()):
        if _norm_no(m.get("lr_no")) in seen:
            continue
        out.append(dict(m, src="Form", idx=i)); seen.add(_norm_no(m.get("lr_no")))
    def k(r):
        try:
            return (dt.date.fromisoformat(r["date"]), r["lr_no"])
        except ValueError:
            return (dt.date.max, r["lr_no"])
    return sorted(out, key=k)

def _xl_wrap_row(ws, r, cols_widths, base=18):
    """Lambe naam (jaise ek se zyada Consignor) agli line mein aa jaayein: wrap + row ki oonchai badhao."""
    import textwrap
    from openpyxl.styles import Alignment
    lines = 1
    for col, w in cols_widths:
        c = ws.cell(r, col)
        txt = str(c.value or "")
        if not txt:
            continue
        c.alignment = Alignment(horizontal=c.alignment.horizontal, vertical="center", wrap_text=True, indent=c.alignment.indent)
        cpl = max(4, int(w * 1.05) - 2)   # Arial 10 mein lagbhag itne akshar ek line mein
        n = sum(max(1, len(textwrap.wrap(part, cpl))) for part in txt.split("\n"))
        lines = max(lines, n)
    ws.row_dimensions[r].height = max(base, 13.5 * lines + 4)

def reg_xlsx(rows, period=""):
    """LR Register ki professional Excel (company naam, address, GSTIN ke saath)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    from openpyxl.worksheet.datavalidation import DataValidation
    ORANGE, BLUE, BAND = "E65100", "0D47A1", "F7F9FC"
    thin = Side(style="thin", color="9E9E9E"); box = Border(left=thin, right=thin, top=thin, bottom=thin)
    F = lambda **k: Font(name="Arial", **k)
    wb = Workbook(); ws = wb.active; ws.title = "LR Register"
    HEADS = ["SN", "Date", "LR Number", "Name of Consignor", "Name of Consignee", "From", "To", "Truck Number"]
    KEYS_ = [None, "date", "lr_no", "consignor", "consignee", "frm", "to", "truck"]
    COLS = "ABCDEFGH"; LC = COLS[len(HEADS) - 1]; CENTER = (1, 2, 3, 8)
    for col, w in zip(COLS, (6, 12, 12, 32, 32, 16, 16, 15)):
        ws.column_dimensions[col].width = w
    def band(row, text, size, color, bold=True, fill=None, h=None):
        ws.merge_cells(f"A{row}:{LC}{row}"); c = ws[f"A{row}"]; c.value = text
        c.font = F(size=size, bold=bold, color=color); c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        if fill:
            for col in COLS:
                ws[f"{col}{row}"].fill = PatternFill("solid", fgColor=fill)
        if h:
            ws.row_dimensions[row].height = h
    band(1, cfg("COMPANY_NAME", "Transport Company").upper(), 18, ORANGE, h=30)
    band(2, cfg("COMPANY_ADDRESS").replace("\n", ", "), 10, "333333", bold=False, h=16)
    info = [x for x in (f"GSTIN: {cfg('GSTIN')}" if cfg("GSTIN") else "", f"Mob: {cfg('MOBILES')}" if cfg("MOBILES") else "", cfg("EMAIL")) if x]
    band(3, "     |     ".join(info), 9.5, "333333", bold=False, h=16)
    band(4, "LR REGISTER" + (f"   ({period})" if period else ""), 13, "FFFFFF", fill=BLUE, h=24)
    ws.row_dimensions[5].height = 6
    HDR, FIRST = 6, 7
    for i, h in enumerate(HEADS):
        c = ws.cell(HDR, i + 1, h)
        c.font = F(size=10.5, bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor=ORANGE)
        c.alignment = Alignment(horizontal="center", vertical="center"); c.border = box
    ws.row_dimensions[HDR].height = 22
    extra = 50   # aage haath se likhne ke liye khaali lines
    LAST = FIRST + len(rows) + extra - 1
    for n in range(len(rows) + extra):
        r = FIRST + n
        if n < len(rows):
            x = rows[n]
            ws.cell(r, 1, n + 1)
            try:
                ws.cell(r, 2, dt.date.fromisoformat(str(x.get("date"))))
            except ValueError:
                ws.cell(r, 2, str(x.get("date") or ""))
            for col in range(3, len(HEADS) + 1):
                ws.cell(r, col, str(x.get(KEYS_[col - 1]) or ""))
        else:
            ws.cell(r, 1, f'=IF(C{r}="","",MAX($A${FIRST}:A{r - 1})+1)')
        for col in range(1, len(HEADS) + 1):
            c = ws.cell(r, col); c.border = box; c.font = F(size=10)
            c.alignment = Alignment(horizontal="center" if col in CENTER else "left", vertical="center", indent=0 if col in CENTER else 1)
            if n % 2:
                c.fill = PatternFill("solid", fgColor=BAND)
            if col >= 3:
                c.number_format = "@"
        ws.cell(r, 2).number_format = "dd-mm-yyyy"
        ws.row_dimensions[r].height = 18
        if n < len(rows):
            _xl_wrap_row(ws, r, [(4, 32), (5, 32), (6, 16), (7, 16), (8, 15)])
    dv = DataValidation(type="date", operator="greaterThan", formula1="DATE(2000,1,1)", allow_blank=True, showErrorMessage=True,
                        errorTitle="Date galat hai", error="Date dd-mm-yyyy mein likhein, jaise 10-12-2026")
    ws.add_data_validation(dv); dv.add(f"B{FIRST}:B{LAST}")
    ws.freeze_panes = f"A{FIRST}"; ws.auto_filter.ref = f"A{HDR}:{LC}{LAST}"
    ws.print_title_rows = f"{HDR}:{HDR}"; ws.print_area = f"A1:{LC}{LAST}"
    ws.page_setup.orientation = "landscape"; ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 0; ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = ws.page_margins.right = 0.4; ws.page_margins.top = 0.5; ws.page_margins.bottom = 0.6
    ws.oddFooter.center.text = "Page &P of &N"; ws.oddFooter.right.text = cfg("COMPANY_NAME"); ws.oddFooter.right.size = 8
    ws.sheet_view.showGridLines = False
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()

def _reg_add_cb():
    ss = st.session_state
    no = str(ss.get("rg_lr", "")).strip()
    if not no:
        ss["rgmsg"] = ("error", "LR Number zaroori hai."); return
    if not (str(ss.get("rg_cnor", "")).strip() or str(ss.get("rg_cnee", "")).strip()):
        ss["rgmsg"] = ("error", "Consignor ya Consignee ka naam daalein."); return
    if any(_norm_no(r["lr_no"]) == _norm_no(no) and (ss.get("rg_edit") is None or r.get("idx") != ss["rg_edit"]) for r in reg_rows(True)):
        ss["rgmsg"] = ("error", f"LR {no} pehle se register mein hai. Dobara nahi joda."); return
    rows = reg_manual()
    _reg_put(rows, {"date": str(ss["rg_date"]), "lr_no": no, "consignor": str(ss.get("rg_cnor", "")).strip(),
                 "consignee": str(ss.get("rg_cnee", "")).strip(), "frm": str(ss.get("rg_frm", "")).strip(),
                 "to": str(ss.get("rg_place_to", "")).strip(), "truck": str(ss.get("rg_truck", "")).strip().upper()})
    try:
        reg_manual_save(rows)
        ss["rgmsg"] = ("success", f"LR {no} " + ("badal di gayi." if ss.get("rg_edit") is not None else "register mein jud gayi."))
        ss["rg_edit"] = None
        for k in ("rg_lr", "rg_cnor", "rg_cnee", "rg_frm", "rg_place_to", "rg_truck"):
            ss[k] = ""
    except Exception as e:
        ss["rgmsg"] = ("error", f"Save nahi hua: {e}")


def register_page():
    ss = st.session_state
    st.subheader("📒 LR Register")
    st.caption("Software mein bani LR apne aap register mein aati hain. Bahar (haath se) bani LR neeche form se jodein.")
    ss.setdefault("rg_date", dt.date.today())
    with st.form("rg_form"):
        a, b = st.columns(2)
        a.date_input("Date", key="rg_date", format="DD-MM-YYYY")
        b.text_input("LR Number", key="rg_lr")
        a.text_input("Name of Consignor", key="rg_cnor")
        b.text_input("Name of Consignee", key="rg_cnee")
        a.text_input("From", key="rg_frm")
        b.text_input("To", key="rg_place_to")
        a.text_input("Truck Number", key="rg_truck")
        st.form_submit_button("💾 Badlav save karein" if ss.get("rg_edit") is not None else "➕ Register mein jodein", type="primary", use_container_width=True, on_click=_reg_add_cb)
    if "rgmsg" in ss:
        kind, txt = ss.pop("rgmsg"); getattr(st, kind)(txt)

    rows_all = reg_rows(st.checkbox("Software mein bani LR bhi register mein dikhayein", value=True, key="rg_inc"))
    dates = []
    for r in rows_all:
        try:
            dates.append(dt.date.fromisoformat(r["date"]))
        except ValueError:
            pass
    f1, f2 = st.columns(2)
    d_from = f1.date_input("Kab se", value=min(dates) if dates else dt.date.today(), format="DD-MM-YYYY", key="rg_from")
    d_to = f2.date_input("Kab tak", value=max(dates + [dt.date.today()]), format="DD-MM-YYYY", key="rg_to")
    def inrange(r):
        try:
            return d_from <= dt.date.fromisoformat(r["date"]) <= d_to
        except ValueError:
            return True
    rows = [r for r in rows_all if inrange(r)]
    st.write(f"**{len(rows)} LR**  ({d_from.strftime('%d-%m-%Y')} se {d_to.strftime('%d-%m-%Y')})")
    if rows:
        import pandas as pd
        pick_table(pd.DataFrame([{"SN": i + 1, "Date": fmt_d(r["date"]), "LR Number": r["lr_no"], "Name of Consignor": r["consignor"],
                                    "Name of Consignee": r["consignee"], "From": r.get("frm", ""), "To": r.get("to", ""),
                                    "Truck Number": r["truck"], "Kahan se": r["src"]}
                                   for i, r in enumerate(rows)]), A_regs(rows), "tb2")
        st.caption(CLICK)
    period = f"{d_from.strftime('%d-%m-%Y')} to {d_to.strftime('%d-%m-%Y')}" if rows else ""
    st.download_button("📥 Excel Register download karein", reg_xlsx(rows, period),
                       file_name=f"LR_Register_{d_from.strftime('%d-%m-%Y')}_to_{d_to.strftime('%d-%m-%Y')}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       type="primary", use_container_width=True)
    rk_reg_pdf(rows, period)

def _bill_table(df, acts):
    """List: line par click karke bill chunein; aakhri mein Edit / Delete."""
    st.caption("👇 List mein kisi bhi bill ki line par click karein, neeche uske Edit / PDF / Print button aa jayenge.")
    return sel_table(df, acts, "sb_table")


def _bill_pick_ui(shown, sel):
    """List click ya Bill number se ek bill chunein; kuch na chuna ho to None."""
    _click_wins(sel, "sb_jump", "_sb_last")
    j1, _j2 = st.columns([3, 1])
    jn = j1.text_input("Ya Bill number likhein", key="sb_jump", placeholder="Bill number").strip().upper()
    if jn:
        hit = [i for i, r in enumerate(shown) if str((r.get("bill") or {}).get("inv_no", "")).strip().upper() == jn]
        if not hit:
            j1.caption("Ye Bill number list mein nahi mila.")
            return None
        pick = hit[0]
    elif sel and sel[0] < len(shown):
        pick = sel[0]
    else:
        st.info("Upar list mein bill par click karein (ya Bill number likhein).")
        return None
    r_ = shown[pick]; b_ = r_.get("bill") or {}
    st.markdown(f"**Chuna gaya Bill: {b_.get('inv_no', '')}** | {b_.get('buyer', '')} | LR {r_.get('lr_no', '')}")
    return pick


def saved_bills_page():
    ss = st.session_state
    st.subheader("🗂️ Saved Bills")
    try:
        rows = [r for r in lr_all(True) if (r.get("bill") or {}).get("inv_no")]
    except Exception as e:
        st.error(f"Bills nahi mil paye: {e}"); return
    if not rows:
        st.info("Abhi koi bill save nahi hua. LR ka bill '🧾 Bill' section se banayein."); return
    def bdate(r):
        try:
            return dt.date.fromisoformat(str(r["bill"].get("inv_date")))
        except ValueError:
            return None
    q = st.text_input("🔍 Dhoondhein (Invoice No / Party / GSTIN / LR No / Truck)", key="sb_q").strip().lower()
    ds = [x for x in (bdate(r) for r in rows) if x]
    f1, f2 = st.columns(2)
    d_from = f1.date_input("Kab se", value=min(ds) if ds else dt.date.today(), format="DD-MM-YYYY", key="sb_from")
    d_to = f2.date_input("Kab tak", value=max(ds + [dt.date.today()]), format="DD-MM-YYYY", key="sb_to")
    def keep(r):
        b = r["bill"]; dd = bdate(r)
        if dd and not (d_from <= dd <= d_to):
            return False
        hay = " ".join(str(x) for x in (b.get("inv_no"), b.get("buyer"), b.get("buyer_gstin"), r["lr_no"], " ".join(b.get("lrs") or []), b.get("vehicle"), r.get("truck"))).lower()
        return q in hay if q else True
    shown = sorted([r for r in rows if keep(r)], key=lambda r: (bdate(r) or dt.date.min, str(r["bill"].get("inv_no"))), reverse=True)
    tot_t = tot_g = 0.0
    table = []
    for r in shown:
        b = r["bill"]; rate, igst, taxable, tax, grand = tax_calc(b)
        tot_t += taxable; tot_g += grand
        table.append({"Invoice No": b.get("inv_no"), "Date": fmt_d(b.get("inv_date")), "LR No": "Bina LR" if is_nolr(r) else ", ".join(b.get("lrs") or [r["lr_no"]]),
                      "Party (Bill to)": b.get("buyer"), "GSTIN": b.get("buyer_gstin", ""),
                      "GST": TAX_OPTS.get(tax_mode(b.get("tax")), ""), "Amount": inr(taxable),
                      "Tax (RCM)": inr(tax) if tax else "", "Bill Total": inr(grand)})
    st.write(f"**{len(shown)} bill**  |  Amount: Rs {inr(tot_t)}  |  Bill Total: Rs {inr(tot_g)}")
    if not shown:
        st.info("In filters mein koi bill nahi mila."); return
    import pandas as pd
    _sel = _bill_table(pd.DataFrame(table), [A_bill(r) for r in shown])
    idx = _bill_pick_ui(shown, _sel)
    if idx is None:
        return
    r = shown[idx]; b = r["bill"]
    try:
        pdf = make_bill_pdf(r, b)
    except Exception as e:
        st.error(f"Bill PDF nahi bani: {e}"); return
    c1, c2 = st.columns(2)
    c1.button("✏️ Bill kholein / badlein", type="primary", use_container_width=True, on_click=open_bill_cb, args=(r["lr_no"],))
    c2.download_button("📄 Bill PDF download", pdf, file_name=bill_pdf_name(r, b), mime="application/pdf", use_container_width=True)
    delete_ui("bill", r["lr_no"], f"Bill {b.get('inv_no', '')}", "Sirf bill hatega, LR saved rahenge.")
    p1, p2 = st.columns(2)
    with p1:
        print_button(pdf, f"🖨️ Bill {b.get('inv_no', '')} Print", "sbp")
    with p2:
        try:
            print_button(make_pdf(r), f"🖨️ LR {r['lr_no']} Print", "sbl")
        except Exception:
            pass
    with st.expander("👁️ Bill ka preview"):
        try:
            st.image(pdf_to_png(pdf), use_container_width=True)
        except Exception as e:
            st.caption(f"Preview nahi bana: {e}")

# ---------- REPORTS: din-wise / mahine-wise LR report (screen + Excel) ----------
def _lr_date(r):
    try:
        return dt.date.fromisoformat(str(r.get("date")))
    except ValueError:
        return None

def report_data(d_from, d_to):
    rows = []
    for r in lr_all():
        dd = _lr_date(r)
        if dd and d_from <= dd <= d_to:
            t = lr_totals(r)   # report ka Total Freight = Freight + Other Charges
            rows.append(dict(r, freight=t["gross"], advance=t["adv"]))
    return sorted(rows, key=lambda r: (_lr_date(r), str(r["lr_no"])))

def _months(d_from, d_to):
    out, y, m = [], d_from.year, d_from.month
    while (y, m) <= (d_to.year, d_to.month):
        out.append(dt.date(y, m, 1)); m += 1
        if m == 13:
            y, m = y + 1, 1
    return out

def report_xlsx(rows, d_from, d_to):
    """3 sheet: Day-wise, Month-wise (dono formulas se LR Details par), aur LR Details."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    ORANGE, BLUE, BAND, TOT = "E65100", "0D47A1", "F7F9FC", "FFF3E0"
    thin = Side(style="thin", color="9E9E9E"); box = Border(left=thin, right=thin, top=thin, bottom=thin)
    F = lambda **k: Font(name="Arial", **k)
    MONEY = '#,##0.00;-#,##0.00;"-"'; CNT = '0;-0;"-"'
    period = f"{d_from.strftime('%d-%m-%Y')} to {d_to.strftime('%d-%m-%Y')}"
    wb = Workbook()

    def header(ws, title, ncol, widths):
        cols = [chr(65 + i) for i in range(ncol)]; lc = cols[-1]
        for col, w in zip(cols, widths):
            ws.column_dimensions[col].width = w
        def band(row, text, size, color, bold=True, fill=None, h=None):
            ws.merge_cells(f"A{row}:{lc}{row}"); c = ws[f"A{row}"]; c.value = text
            c.font = F(size=size, bold=bold, color=color); c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            if fill:
                for col in cols:
                    ws[f"{col}{row}"].fill = PatternFill("solid", fgColor=fill)
            if h:
                ws.row_dimensions[row].height = h
        band(1, cfg("COMPANY_NAME", "Transport Company").upper(), 16, ORANGE, h=26)
        band(2, cfg("COMPANY_ADDRESS").replace("\n", ", "), 9.5, "333333", bold=False, h=15)
        info = [x for x in (f"GSTIN: {cfg('GSTIN')}" if cfg("GSTIN") else "", f"Mob: {cfg('MOBILES')}" if cfg("MOBILES") else "") if x]
        band(3, "     |     ".join(info), 9, "333333", bold=False, h=15)
        band(4, f"{title}   ({period})", 12.5, "FFFFFF", fill=BLUE, h=22)
        ws.row_dimensions[5].height = 6
        ws.sheet_view.showGridLines = False
        ws.page_setup.paperSize = ws.PAPERSIZE_A4; ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True; ws.print_options.horizontalCentered = True
        ws.page_margins.left = ws.page_margins.right = 0.4
        ws.oddFooter.center.text = "Page &P of &N"; ws.oddFooter.right.text = cfg("COMPANY_NAME"); ws.oddFooter.right.size = 8
        return cols

    def head_row(ws, heads, r=6):
        for i, h in enumerate(heads):
            c = ws.cell(r, i + 1, h); c.font = F(size=10, bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor=ORANGE); c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True); c.border = box
        ws.row_dimensions[r].height = 30

    def style_row(ws, r, n, ncol, center=(), fmt=None, total=False):
        for col in range(1, ncol + 1):
            c = ws.cell(r, col); c.border = box; c.font = F(size=10, bold=total)
            c.alignment = Alignment(horizontal="center" if col in center else ("right" if fmt and col in fmt else "left"), vertical="center", indent=0 if (col in center or (fmt and col in fmt)) else 1)
            if total:
                c.fill = PatternFill("solid", fgColor=TOT)
            elif n % 2:
                c.fill = PatternFill("solid", fgColor=BAND)
            if fmt and col in fmt:
                c.number_format = fmt[col]

    # ---- LR Details (pehle bana lete hain, baaki sheet isse formulas lete hain) ----
    det = wb.active; det.title = "LR Details"
    wd = header(det, "LR DETAILS", 13, (6, 11, 11, 26, 26, 13, 13, 13, 11, 10, 13, 13, 13))
    head_row(det, ["SN", "Date", "LR Number", "Consignor", "Consignee", "From", "To", "Truck No.", "Weight", "Freight Type",
                   "Total Freight (Rs)", "Advance (Rs)", "Balance (Rs)"])
    FIRST = 7
    for n, r in enumerate(rows):
        i = FIRST + n
        vals = [n + 1, _lr_date(r), str(r["lr_no"]), r.get("consignor", ""), r.get("consignee", ""), r.get("frm", ""), r.get("to", ""),
                r.get("truck", ""), wtxt(r), r.get("ftype", ""), num(r.get("freight")), num(r.get("advance"))]
        for col, v in enumerate(vals, 1):
            det.cell(i, col, v)
        det.cell(i, 13, f"=K{i}-L{i}")
        style_row(det, i, n, 13, center=(1, 2, 3, 8, 10), fmt={11: MONEY, 12: MONEY, 13: MONEY})
        det.cell(i, 2).number_format = "dd-mm-yyyy"
        _xl_wrap_row(det, i, [(4, 26), (5, 26), (6, 13), (7, 13), (8, 13), (9, 11)])
    last = FIRST + max(len(rows), 1) - 1
    tr = last + 1
    det.cell(tr, 1, "Total"); det.merge_cells(f"A{tr}:J{tr}")
    for col, L in ((11, "K"), (12, "L"), (13, "M")):
        det.cell(tr, col, f"=SUM({L}{FIRST}:{L}{last})")
    style_row(det, tr, 0, 13, center=(1,), fmt={11: MONEY, 12: MONEY, 13: MONEY}, total=True)
    det.freeze_panes = f"A{FIRST}"; det.auto_filter.ref = f"A6:M{last}"; det.print_title_rows = "6:6"
    det.page_setup.orientation = "landscape"
    RNG = lambda col: f"'LR Details'!${col}${FIRST}:${col}${last}"

    # ---- Day-wise ----
    dw = wb.create_sheet("Day-wise", 0)
    header(dw, "DAY-WISE LR REPORT", 7, (6, 13, 12, 10, 16, 16, 16))
    head_row(dw, ["SN", "Date", "Day", "No. of LR", "Total Freight (Rs)", "Advance (Rs)", "Balance (Rs)"])
    days = [d_from + dt.timedelta(days=k) for k in range((d_to - d_from).days + 1)]
    for n, day in enumerate(days):
        i = FIRST + n
        dw.cell(i, 1, n + 1); dw.cell(i, 2, day); dw.cell(i, 3, day.strftime("%A"))
        dw.cell(i, 4, f"=COUNTIFS({RNG('B')},B{i})")
        dw.cell(i, 5, f"=SUMIFS({RNG('K')},{RNG('B')},B{i})")
        dw.cell(i, 6, f"=SUMIFS({RNG('L')},{RNG('B')},B{i})")
        dw.cell(i, 7, f"=E{i}-F{i}")
        style_row(dw, i, n, 7, center=(1, 2, 3, 4), fmt={4: CNT, 5: MONEY, 6: MONEY, 7: MONEY})
        dw.cell(i, 2).number_format = "dd-mm-yyyy"
    dl = FIRST + len(days) - 1; t = dl + 1
    dw.cell(t, 1, "Total"); dw.merge_cells(f"A{t}:C{t}")
    for col, L in ((4, "D"), (5, "E"), (6, "F"), (7, "G")):
        dw.cell(t, col, f"=SUM({L}{FIRST}:{L}{dl})")
    style_row(dw, t, 0, 7, center=(1, 4), fmt={4: CNT, 5: MONEY, 6: MONEY, 7: MONEY}, total=True)
    dw.freeze_panes = f"A{FIRST}"; dw.print_title_rows = "6:6"; dw.page_setup.orientation = "portrait"

    # ---- Month-wise ----
    mw = wb.create_sheet("Month-wise", 1)
    header(mw, "MONTH-WISE LR REPORT", 6, (6, 16, 10, 17, 17, 17))
    head_row(mw, ["SN", "Month", "No. of LR", "Total Freight (Rs)", "Advance (Rs)", "Balance (Rs)"])
    months = _months(d_from, d_to)
    for n, m1 in enumerate(months):
        i = FIRST + n
        nxt = dt.date(m1.year + (m1.month == 12), m1.month % 12 + 1, 1)
        lo, hi = max(m1, d_from), min(nxt - dt.timedelta(days=1), d_to)
        mw.cell(i, 1, n + 1); mw.cell(i, 2, m1.strftime("%B %Y"))
        cond = f'{RNG("B")},">="&DATE({lo.year},{lo.month},{lo.day}),{RNG("B")},"<="&DATE({hi.year},{hi.month},{hi.day})'
        mw.cell(i, 3, f"=COUNTIFS({cond})")
        mw.cell(i, 4, f"=SUMIFS({RNG('K')},{cond})")
        mw.cell(i, 5, f"=SUMIFS({RNG('L')},{cond})")
        mw.cell(i, 6, f"=D{i}-E{i}")
        style_row(mw, i, n, 6, center=(1, 2, 3), fmt={3: CNT, 4: MONEY, 5: MONEY, 6: MONEY})
    ml = FIRST + len(months) - 1; t = ml + 1
    mw.cell(t, 1, "Total"); mw.merge_cells(f"A{t}:B{t}")
    for col, L in ((3, "C"), (4, "D"), (5, "E"), (6, "F")):
        mw.cell(t, col, f"=SUM({L}{FIRST}:{L}{ml})")
    style_row(mw, t, 0, 6, center=(1, 3), fmt={3: CNT, 4: MONEY, 5: MONEY, 6: MONEY}, total=True)
    mw.freeze_panes = f"A{FIRST}"; mw.page_setup.orientation = "portrait"
    wb.active = 0
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()

def reports_page():
    import pandas as pd
    st.subheader("📊 LR Reports")
    today = dt.date.today()
    fy0 = today.year if today.month >= 4 else today.year - 1
    mode = st.radio("Kis samay ki report?", ["Is mahina", "Mahina chunein", "Financial year", "Apni dates"], horizontal=True, key="rp_mode")
    if mode == "Is mahina":
        d_from, d_to = today.replace(day=1), today
    elif mode == "Mahina chunein":
        opts = []
        y, m = today.year, today.month
        for _ in range(24):
            opts.append(dt.date(y, m, 1)); m -= 1
            if m == 0:
                y, m = y - 1, 12
        m1 = st.selectbox("Mahina", opts, format_func=lambda x: x.strftime("%B %Y"), key="rp_month")
        nxt = dt.date(m1.year + (m1.month == 12), m1.month % 12 + 1, 1)
        d_from, d_to = m1, min(nxt - dt.timedelta(days=1), today) if m1 <= today else nxt - dt.timedelta(days=1)
    elif mode == "Financial year":
        fy = st.selectbox("Financial year", [fy0 - k for k in range(5)], format_func=lambda y: f"{y}-{str(y + 1)[2:]} (Apr {y} - Mar {y + 1})", key="rp_fy")
        d_from, d_to = dt.date(fy, 4, 1), min(dt.date(fy + 1, 3, 31), today)
    else:
        c1, c2 = st.columns(2)
        d_from = c1.date_input("Kab se", value=today.replace(day=1), format="DD-MM-YYYY", key="rp_from")
        d_to = c2.date_input("Kab tak", value=today, format="DD-MM-YYYY", key="rp_to")
        if d_to < d_from:
            st.error("'Kab tak' ki date 'Kab se' ke baad honi chahiye."); return
    try:
        rows = report_data(d_from, d_to)
    except Exception as e:
        st.error(f"LR nahi mil paye: {e}"); return
    fr = sum(num(r.get("freight")) for r in rows); adv = sum(num(r.get("advance")) for r in rows)
    st.caption(f"{d_from.strftime('%d-%m-%Y')} se {d_to.strftime('%d-%m-%Y')}")
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Kul LR", len(rows)); k2.metric("Freight", f"₹ {inr(fr)}"); k3.metric("Advance", f"₹ {inr(adv)}"); k4.metric("Balance", f"₹ {inr(fr - adv)}")
    if not rows:
        st.info("Is samay mein koi LR nahi bani.")
    t1, t2, t3 = st.tabs(["📅 Day-wise", "🗓️ Month-wise", "📄 LR list"])
    with t1:
        by = {}
        for r in rows:
            g = by.setdefault(_lr_date(r), [0, 0.0, 0.0]); g[0] += 1; g[1] += num(r.get("freight")); g[2] += num(r.get("advance"))
        st.dataframe(pd.DataFrame([{"Date": dd.strftime("%d-%m-%Y"), "Day": dd.strftime("%A"), "No. of LR": v[0],
                                    "Total Freight": inr(v[1]), "Advance": inr(v[2]), "Balance": inr(v[1] - v[2])}
                                   for dd, v in sorted(by.items())]), hide_index=True, use_container_width=True)
        st.caption("Screen par sirf LR wale din. Excel mein poore samay ka har din aata hai.")
    with t2:
        bm = {}
        for r in rows:
            k = _lr_date(r).replace(day=1); g = bm.setdefault(k, [0, 0.0, 0.0]); g[0] += 1; g[1] += num(r.get("freight")); g[2] += num(r.get("advance"))
        st.dataframe(pd.DataFrame([{"Month": k.strftime("%B %Y"), "No. of LR": v[0], "Total Freight": inr(v[1]), "Advance": inr(v[2]),
                                    "Balance": inr(v[1] - v[2])} for k, v in sorted(bm.items())]), hide_index=True, use_container_width=True)
    with t3:
        pick_table(pd.DataFrame([{"Date": _lr_date(r).strftime("%d-%m-%Y"), "LR No": r["lr_no"], "Consignor": r.get("consignor", ""),
                                    "Consignee": r.get("consignee", ""), "From": r.get("frm", ""), "To": r.get("to", ""),
                                    "Truck": r.get("truck", ""), "Total Freight": inr(num(r.get("freight")))} for r in rows]), [A_lr(r) for r in rows], "tb3")
        st.caption(CLICK)
    st.download_button("📥 Excel Report download karein (Day-wise + Month-wise + LR Details)", report_xlsx(rows, d_from, d_to),
                       file_name=f"LR_Report_{d_from.strftime('%d-%m-%Y')}_to_{d_to.strftime('%d-%m-%Y')}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary", use_container_width=True)
    rk_lr_pdf(rows, d_from, d_to)

# ---------- Password (login ID nahi, sirf password) ----------
import secrets as _secrets

def _pw_hash(pw, salt=None):
    salt = salt or _secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), 200_000).hex()
    return f"{salt}${h}"

def _pw_ok(pw, stored):
    try:
        salt, h = stored.split("$", 1)
        return hmac.compare_digest(_pw_hash(pw, salt).split("$", 1)[1], h)
    except Exception:
        return False

def pw_get():
    """Saved password ka hash ('' = abhi password nahi bana). Online ho to Supabase, warna lr.db."""
    sb = _sb()
    if sb:
        import requests
        r = requests.get(sb[0] + f"/rest/v1/{SB_TABLE}?select=data&lr_no=eq.{PW_ROW}", headers=sb[1], timeout=20)
        _chk(r)
        rows = r.json()
        return rows[0]["data"] if rows else ""
    with db() as c:
        r = c.execute("select v from settings where k='APP_PASSWORD_HASH'").fetchone()
    return r[0] if r and r[0] else ""

def pw_set(pw):
    hv = _pw_hash(pw)
    sb = _sb()
    if sb:
        import requests
        h = dict(sb[1]); h["Prefer"] = "resolution=merge-duplicates"
        r = requests.post(sb[0] + "/rest/v1/" + SB_TABLE + "?on_conflict=lr_no", headers=h, timeout=20,
                          json={"lr_no": PW_ROW, "data": hv, "updated": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z"})
        _chk(r)
        return
    with db() as c:
        c.execute("insert or replace into settings values('APP_PASSWORD_HASH', ?)", (hv,))

def pw_check(pw, stored):
    """Saved password, ya secrets ka MASTER_PASSWORD (password bhool jaane par)."""
    master = str(S.get("MASTER_PASSWORD", "")).strip()
    return bool(pw) and ((stored and _pw_ok(pw, stored)) or (master and hmac.compare_digest(pw, master)))

def _login_header(name, emoji="🚚", logo_file="logo.png"):
    """Login page par beech mein company ka logo aur naam (logo na ho to purana title)."""
    import base64, html as _h
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), logo_file)
    if os.path.exists(p):
        try:
            b64 = base64.b64encode(open(p, "rb").read()).decode()
            st.markdown(
                f'<div style="text-align:center;margin:6px 0 2px"><img src="data:image/png;base64,{b64}" '
                f'style="max-height:140px;max-width:85%;object-fit:contain"></div>'
                f'<h2 style="text-align:center;margin:4px 0 10px">{_h.escape(str(name))}</h2>', unsafe_allow_html=True)
            return
        except Exception:
            pass
    st.title(f"{emoji} {name}")


def login_gate():
    ss = st.session_state
    if ss.get("auth"):
        return
    try:
        stored = pw_get()
    except Exception as e:
        st.error(f"Password check nahi ho paya: {e}")
        st.stop()
    _login_header((cfg("COMPANY_NAME") or "Voice LR"), "🚚")
    if not stored:
        st.subheader("🔐 Naya password banayein")
        st.caption("Pehli baar: app ke liye password rakhein. Aage se app kholne par sirf yahi password daalna hoga.")
        with st.form("pw_new"):
            p1 = st.text_input("Naya password", type="password")
            p2 = st.text_input("Password dobara", type="password")
            if st.form_submit_button("✅ Password set karein", type="primary", use_container_width=True):
                if len(p1) < 4:
                    st.error("Password kam se kam 4 akshar ka rakhein.")
                elif p1 != p2:
                    st.error("Dono password ek jaise nahi hain.")
                else:
                    try:
                        pw_set(p1); ss["auth"] = True; st.rerun()
                    except Exception as e:
                        st.error(f"Password save nahi hua: {e}")
    else:
        st.subheader("🔐 Password daalein")
        with st.form("pw_login"):
            p = st.text_input("Password", type="password")
            if st.form_submit_button("🔓 Kholein", type="primary", use_container_width=True):
                if pw_check(p, stored):
                    ss["auth"] = True; st.rerun()
                else:
                    st.error("Password galat hai.")
    st.stop()

# ---------- QR viewer: QR scan karne par LR khulta hai ----------
if "lr" in st.query_params or "no" in st.query_params:
    try:
        if "no" in st.query_params:
            _no = str(st.query_params["no"])
            if not S.get("QR_SECRET") or not hmac.compare_digest(lr_no_sig(_no), str(st.query_params.get("k", ""))):
                raise ValueError("signature galat")
            _d = next((x for x in lr_all() if _norm_no(x["lr_no"]) == _norm_no(_no)), None)
            if not _d:
                st.warning("Ye LR abhi save nahi hui hai ya hata di gayi hai."); st.stop()
        else:
            _d = lr_from_token(str(st.query_params["lr"]))
        st.title("🚚 " + (cfg("COMPANY_NAME") or "LR"))
        st.subheader(f"LR No: {_d['lr_no']}")
        _pdf = make_pdf(_d)
        _png = pdf_to_png(_pdf)
        if _png:
            st.image(_png, use_container_width=True)
        else:
            st.info(f"{_d['frm']} se {_d['to']} | {_d['consignor']} -> {_d['consignee']} | Truck {_d['truck']}")
        st.download_button("📄 LR PDF download karein", _pdf, file_name=pdf_name(_d), mime="application/pdf",
                           use_container_width=True, type="primary")
    except Exception:
        st.error("Ye LR link sahi nahi hai ya badal diya gaya hai. Nayi QR scan karein.")
    st.stop()


# ---------- Bill QR viewer: QR scan karne par bill khulta hai ----------
if "bill" in st.query_params:
    try:
        _d, _b = bill_from_token(str(st.query_params["bill"]))
        st.title("🧾 " + (cfg("COMPANY_NAME") or "Invoice"))
        st.subheader(f"Invoice No: {_b['inv_no']}  |  LR: {_d['lr_no']}")
        _pdf = make_bill_pdf(_d, _b)
        _png = pdf_to_png(_pdf)
        if _png:
            st.image(_png, use_container_width=True)
        st.download_button("📄 Bill PDF download karein", _pdf, file_name=bill_pdf_name(_d, _b), mime="application/pdf",
                           use_container_width=True, type="primary")
    except Exception:
        st.error("Ye bill link sahi nahi hai ya badal diya gaya hai. Nayi QR scan karein.")
    st.stop()


# ---------- SOFTWARE_ACCESS (Secrets): "on" / "off" - poora software chalu ya band ----------
def access_on():
    """Secrets mein SOFTWARE_ACCESS na ho to chalu. off / false / no / 0 / band = band."""
    v = next((v for k, v in S.items() if str(k).strip().upper() == "SOFTWARE_ACCESS"), "on")
    return str(v).strip().lower() not in ("off", "false", "no", "0", "band", "stop", "disabled")

if not access_on():
    st.session_state["auth"] = False      # jo pehle se login hain wo bhi bahar
    _login_header(cfg("COMPANY_NAME") or "Voice LR")
    st.error("🔒 Software ka access abhi band hai.")
    st.info(str(S.get("ACCESS_MESSAGE") or "Dobara chalu karwane ke liye SSG Softech Solution se sampark karein: 9993199719"))
    st.caption("Aapka saara data surakshit hai.")
    st.stop()

login_gate()

# ---------- UI ----------
init()   # yahan, taaki saare helper functions pehle ban chuke hon (warna agla LR number galat aata tha)
st.title("🎤 बोलकर या फॉर्म भरकर LR बनाएं")
with st.expander("📲 Mobile par icon banayein – baar baar WhatsApp mein link na dhoondhein"):
    st.markdown(
        "Ek baar ye kar lein, phir mobile ki screen par software ka **icon** ban jayega. Us par tap karte hi software seedha khulega.\n\n"
        "**Android (Chrome):**\n"
        "1. Ye software **Chrome** mein kholein (WhatsApp ke andar khula ho to upar ⋮ dabakar **Open in Chrome** chunein).\n"
        "2. Chrome mein upar daayein **⋮ (teen dot)** dabayein.\n"
        "3. **Add to Home screen** (ya *Home screen par jodein*) dabayein, naam rakhein, phir **Add**.\n\n"
        "**iPhone (Safari):**\n"
        "1. Ye software **Safari** mein kholein.\n"
        "2. Neeche **Share ⬆️** button dabayein.\n"
        "3. **Add to Home Screen** chunkar **Add** dabayein.\n\n"
        "💡 Computer par: Chrome mein upar address bar ke paas ⭐ dabakar bookmark kar lein, ya ⋮ → *Cast, save and share* → **Install page as app**."
    )
st.caption(cfg("COMPANY_NAME"))
# ---------- 💾 Backup / Restore (saara data ek file mein; password kabhi file mein nahi jaata) ----------
def _bk_skip(k):
    k = str(k or "")
    return k == globals().get("PW_ROW", "__APP_PASSWORD__") or "PASSWORD" in k.upper()

def _bk_sb_fetch(sb):
    import requests
    out, off = [], 0
    while True:
        r = requests.get(sb[0] + "/rest/v1/" + SB_TABLE + f"?select=lr_no,data,updated&order=lr_no.asc&limit=1000&offset={off}", headers=sb[1], timeout=60)
        _chk(r)
        part = r.json()
        out += part; off += len(part)
        if len(part) < 1000:
            return out

def backup_make():
    """Saare LR, bill, party aur settings ek JSON dict mein."""
    out = {"app": "VoiceLR", "made": dt.datetime.now().isoformat(timespec="seconds"), "version": 1,
           "rows": [], "settings": {}, "parties": []}
    sb = _sb()
    if sb:
        for x in _bk_sb_fetch(sb):
            if not _bk_skip(x.get("lr_no")):
                out["rows"].append({"lr_no": x["lr_no"], "data": x.get("data") or "", "updated": x.get("updated") or ""})
    else:
        for d in lr_all(True):
            out["rows"].append({"lr_no": d["lr_no"], "data": json.dumps(lr_pack(d), ensure_ascii=False), "updated": d.get("_updated", "")})
    with db() as c:   # Company Details aur baaki settings
        try:
            for k, v in c.execute("select k, v from settings"):
                if not _bk_skip(k):
                    out["settings"][k] = v
        except Exception:
            pass
        try:
            out["parties"] = [r[0] for r in c.execute("select name from parties")]
        except Exception:
            pass
    return out

def backup_excel(bk):
    """Padhne layak Excel: LR sheet + Bills sheet (sirf dekhne/rakhne ke liye; restore JSON se hota hai)."""
    import io
    lrs, bills = [], []
    for x in bk["rows"]:
        if str(x["lr_no"]).startswith("__"):
            continue
        try:
            d = json.loads(x["data"])
        except Exception:
            continue
        try:
            pk, pg, ds = items_summary(d.get("items") or [])
        except Exception:
            pk, pg, ds = d.get("packages", ""), d.get("packing", ""), d.get("descr", "")
        lrs.append({"LR No": d.get("lr_no", ""), "Date": d.get("date", ""), "Consignor": d.get("consignor", ""),
                    "Consignee": d.get("consignee", ""), "From": d.get("frm", ""), "To": d.get("to", ""),
                    "Truck": d.get("truck", ""), "Packages": pk, "Packing": pg, "Description": ds,
                    "Weight": d.get("weight", ""), "Freight": d.get("freight", ""), "Advance": d.get("advance", ""),
                    "Pay Type": d.get("ftype", ""), "PO No": d.get("po_no", ""), "Bill No": (d.get("bill") or {}).get("inv_no", "")})
        b = d.get("bill")
        if b:
            bills.append({"Bill No": b.get("inv_no", ""), "Bill Date": b.get("inv_date", ""), "Party": b.get("buyer", ""),
                          "LR No": d.get("lr_no", ""), "Amount": b.get("amount", "") or d.get("freight", ""),
                          "Tax": b.get("tax", ""), "Remarks": b.get("remarks", "")})
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        pd.DataFrame(lrs or [{"LR No": ""}]).to_excel(w, sheet_name="LR", index=False)
        pd.DataFrame(bills or [{"Bill No": ""}]).to_excel(w, sheet_name="Bills", index=False)
    return buf.getvalue(), len(lrs), len(bills)

def backup_restore(bk):
    """Backup file ka data wapas daalta hai. Jo LR software mein abhi hain aur file mein nahi, wo nahi mitte."""
    rows = [x for x in bk.get("rows", []) if x.get("lr_no") and not _bk_skip(x.get("lr_no"))]
    n = 0
    sb = _sb()
    if sb:
        import requests
        h = dict(sb[1]); h["Prefer"] = "resolution=merge-duplicates"
        for i in range(0, len(rows), 500):
            part = [{"lr_no": x["lr_no"], "data": x["data"], "updated": x.get("updated") or "2000-01-01T00:00:00Z"} for x in rows[i:i + 500]]
            r = requests.post(sb[0] + "/rest/v1/" + SB_TABLE + "?on_conflict=lr_no", headers=h, timeout=60, json=part)
            _chk(r)
        n = len([x for x in rows if not str(x["lr_no"]).startswith("__")])
    else:
        for x in rows:
            if str(x["lr_no"]).startswith("__"):
                kv_set(x["lr_no"], x["data"])
                continue
            try:
                d = json.loads(x["data"])
            except Exception:
                continue
            d.setdefault("lr_no", x["lr_no"])
            try:
                d["packages"], d["packing"], d["descr"] = items_summary(d.get("items") or [])
            except Exception:
                pass
            for k in ("consignor", "consignee"):
                d.setdefault(k, "")
            lr_save(d); n += 1
    with db() as c:
        for k, v in (bk.get("settings") or {}).items():
            if not _bk_skip(k):
                c.execute("insert or replace into settings values(?,?)", (k, v))
        for p in bk.get("parties") or []:
            try:
                c.execute("insert or ignore into parties values(?)", (p,))
            except Exception:
                pass
    try:
        _lr_cache().clear()
    except Exception:
        pass
    st.cache_data.clear()
    return n

def backup_page():
    st.subheader("💾 Data Backup / Restore")
    if "is_super" in globals() and not is_super():
        st.warning("Backup / Restore sirf Super Admin kar sakta hai.")
        return
    try:
        where = storage_mode()
    except Exception:
        where = "Supabase (online)" if _sb() else "Is computer ki file"
    st.caption(f"Data abhi yahan hai: **{where}**. Hafte mein kam se kam ek baar backup download karke mobile / computer / Google Drive mein rakh lein.")
    st.markdown("#### 1️⃣ Backup download karein")
    if st.button("📦 Backup taiyaar karein", type="primary", key="bk_make"):
        try:
            with st.spinner("Saara data ikattha ho raha hai..."):
                bk = backup_make()
                st.session_state["_bk"] = (json.dumps(bk, ensure_ascii=False).encode("utf-8"), backup_excel(bk), bk["made"])
        except Exception as e:
            st.error(f"Backup nahi ban paya: {e}")
    if st.session_state.get("_bk"):
        js, (xl, n_lr, n_bill), made = st.session_state["_bk"]
        stamp = made[:16].replace(":", "-").replace("T", "_")
        st.success(f"Backup taiyaar ({made[:16].replace('T', ' ')}): **{n_lr} LR**, **{n_bill} Bill**.")
        a, b_ = st.columns(2)
        a.download_button("⬇️ Poora Backup (.json) – restore ke liye", js, f"VoiceLR_Backup_{stamp}.json", "application/json",
                          use_container_width=True, key="bk_dl_json")
        b_.download_button("⬇️ Excel (LR + Bills) – dekhne ke liye", xl, f"VoiceLR_Data_{stamp}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True, key="bk_dl_xl")
        st.caption("🔒 Password backup file mein nahi jaata. JSON file sambhal kar rakhein, isme aapka poora data hai.")
    st.divider()
    st.markdown("#### 2️⃣ Backup se data wapas laayein (Restore)")
    st.caption("Pehle liya hua **.json** backup chunein. File ke LR / Bill software mein wapas aa jayenge. Jo LR abhi software mein hain aur file mein nahi, wo nahi mitenge. Same LR number ho to file wala data lag jayega.")
    up = st.file_uploader("Backup file (.json)", type=["json"], key="bk_up")
    if up is not None:
        try:
            bk = json.loads(up.getvalue().decode("utf-8"))
            assert isinstance(bk, dict) and isinstance(bk.get("rows"), list)
        except Exception:
            st.error("Ye sahi backup file nahi hai. Isi software ka '📦 Backup' wala .json file chunein.")
            return
        n = len([x for x in bk["rows"] if not str(x.get("lr_no", "")).startswith("__")])
        nb = 0
        for x in bk["rows"]:
            try:
                nb += 1 if json.loads(x.get("data") or "{}").get("bill") else 0
            except Exception:
                pass
        st.info(f"File: {str(bk.get('made', ''))[:16].replace('T', ' ')} ka backup – **{n} LR**, **{nb} Bill**.")
        ok = st.checkbox("Haan, main is backup ka data software mein wapas daalna chahta hoon", key="bk_ok")
        if st.button("♻️ Restore karein", type="primary", disabled=not ok, key="bk_restore"):
            try:
                with st.spinner("Data wapas daala ja raha hai..."):
                    cnt = backup_restore(bk)
                st.success(f"✅ {cnt} LR wapas aa gaye. 'Saved LR' / 'Saved Bills' mein dekh lein.")
            except Exception as e:
                st.error(f"Restore nahi ho paya: {e}")

# ===================== TURANT DELETE + "WAPAS LAAYEIN" + HAR LINE MEIN EDIT / DELETE =====================
# Ek click = delete (kuch poochha nahi jaata). Usi page par "Wapas laayein" se entry jaisi thi waisi hi laut aati hai.
HAS_BTN = hasattr(st.column_config, "ButtonColumn")   # list ke andar button (naya Streamlit)
CLICK = "👉 Har line ke aakhir mein ✏️ Edit aur 🗑️ Delete hai (mobile par list ko side mein khiskayein)." if HAS_BTN else "👆 Line par click karein, neeche Edit aur Delete aayega."
_FULL = {"width": "stretch"} if tuple(int(x) for x in re.findall(r"\d+", st.__version__)[:2]) >= (1, 52) else {"use_container_width": True}

def _can_del():
    return True

def _row_url(sb):
    return sb[0] + "/rest/v1/" + SB_TABLE

def _row_get(key):
    """Database ki ek poori line jaisi hai waisi (na ho to None)."""
    sb = _sb(); key = str(key)
    if sb:
        import requests
        r = requests.get(_row_url(sb), headers=sb[1], params={"select": "lr_no,data,updated", "lr_no": "eq." + key}, timeout=20)
        _chk(r); j = r.json()
        return j[0] if j else None
    with db() as c:
        if key.startswith("__"):
            r = c.execute("select v from settings where k=?", (key,)).fetchone()
            return {"data": r[0]} if r else None
        c.row_factory = sqlite3.Row
        r = c.execute("select * from lr where lr_no=?", (key,)).fetchone()
        return dict(r) if r else None

def _row_put(key, row):
    sb = _sb(); key = str(key)
    if sb:
        import requests
        h = dict(sb[1]); h["Prefer"] = "resolution=merge-duplicates"
        _chk(requests.post(_row_url(sb), headers=h, params={"on_conflict": "lr_no"}, json={"lr_no": key, "data": row["data"], "updated": row["updated"]}, timeout=20))
        return
    with db() as c:
        if key.startswith("__"):
            c.execute("insert or replace into settings(k, v) values(?,?)", (key, row["data"]))
        else:
            ks = list(row)
            c.execute(f"insert or replace into lr({','.join(ks)}) values({','.join('?' * len(ks))})", [row[k] for k in ks])

def _row_del(key):
    sb = _sb(); key = str(key)
    if sb:
        import requests
        h = dict(sb[1]); h["Prefer"] = "return=representation"
        r = requests.delete(_row_url(sb), headers=h, params={"lr_no": "eq." + key}, timeout=20)
        _chk(r)
        if not r.json():
            raise RuntimeError("Supabase ne entry nahi hatayi")
        return
    with db() as c:
        c.execute("delete from settings where k=?" if key.startswith("__") else "delete from lr where lr_no=?", (key,))

def _row_edit(ops, key, fn):
    """Line ka data badlo; purani line 'Wapas laayein' ke liye yaad rakho."""
    r = _row_get(key)
    if not r or not r.get("data"):
        raise RuntimeError(f"{key} nahi mila")
    ops.append((key, r)); d = json.loads(r["data"]); fn(d)
    n = dict(r, data=json.dumps(d, ensure_ascii=False))
    if not str(key).startswith("__"):
        n["updated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if _sb() else dt.datetime.now().isoformat(timespec="seconds")
    _row_put(key, n)

def _row_drop(ops, key):
    r = _row_get(key)
    if not r:
        raise RuntimeError("ye entry ab list mein nahi hai")
    ops.append((key, r)); _row_del(key)

def _undo_ops(ops):
    for o in reversed(ops):
        if callable(o):
            o()
        else:
            _row_put(*o)

def _fresh():
    """Delete / wapas ke baad har list taaza ho."""
    st.cache_data.clear()
    pass

def _all_lr():
    return lr_all(True)

def _bill_auto(ds):
    """Bill ke wo khaane jo LR se apne aap bharte hain."""
    if not ds:
        return {}
    uniq = lambda vs: ", ".join(dict.fromkeys(str(v) for v in vs if v)); nos = ", ".join(str(x["lr_no"]) for x in ds)
    return {"dn": nos, "disp_doc": nos, "dn_date": str(ds[0].get("date", "")), "vehicle": uniq(x.get("truck", "") for x in ds), "dest": uniq(x.get("to", "") for x in ds)}

def _bill_unlink(inv, lrs, ops):
    pass

def _bill_del(rows, main, ops):
    """Bill hatao. LR rehte hain."""
    n = _norm_no(main["lr_no"]); inv = str((main.get("bill") or {}).get("inv_no", ""))
    for x in rows:
        if _norm_no((x.get("billed_in") or {}).get("lr")) == n:
            _row_edit(ops, x["lr_no"], lambda d: d.pop("billed_in", None))
    _row_edit(ops, main["lr_no"], lambda d: d.pop("bill", None))
    _bill_unlink(inv, [], ops)
    return inv

def _trim(x):
    return f"{x:.2f}".rstrip("0").rstrip(".") if x else ""

def _bill_drop(rows, main, n, ops):
    """Kai LR wale bill se ek LR nikaalo; bill baaki LR ka bana rehta hai. Bill hi hat gaya to uska number lautata hai."""
    b = json.loads(json.dumps(main["bill"])); by = {_norm_no(x["lr_no"]): x for x in rows}; m = _norm_no(main["lr_no"])
    own = "rows" if b.get("rows") else "lines"
    ls = b["rows"] if own == "rows" else bill_lines(main, b)
    keep = [x for x in ls if _norm_no(x.get("lr_no")) != n]
    left = [by[k] for k in dict.fromkeys(_norm_no(x.get("lr_no")) for x in keep) if k in by and (k == m or not by[k].get("bill"))]
    if not keep or not left:
        return _bill_del(rows, main, ops)
    head = main if m != n else left[0]
    if own == "rows":
        b["rows"] = keep
    else:
        was = _bill_auto([by[_norm_no(x.get("lr_no"))] for x in ls if _norm_no(x.get("lr_no")) in by]); now = _bill_auto(left)
        for k, v in now.items():      # haath se badla hua mat chhedo
            if k in b and str(b.get(k) or "").strip().upper() == str(was.get(k) or "").strip().upper():
                b[k] = v
        b["lines"] = keep; b["lrs"] = [str(x.get("lr_no")) for x in keep]
        for k in ("rate", "runit", "descr", "hamali", "extra", "fr", "oth", "pickup"):
            if k in b:
                b[k] = keep[0].get(k, "")
        if "qty" in b:
            b["qty"] = keep[0].get("qty", "") if len(keep) == 1 else qty_total(keep)
        b["amount"] = _trim(round(sum(num(x.get("amount")) + sum(num(x.get(k)) for k in ()) for x in keep), 2))
    h = _norm_no(head["lr_no"])
    for x in [main] if h == m else left if own == "lines" else [head]:
        def fn(d, me=_norm_no(x["lr_no"]) == h):
            if me:
                d["bill"] = b; d.pop("billed_in", None)
            else:
                d.pop("bill", None); d["billed_in"] = {"inv_no": b.get("inv_no", ""), "lr": head["lr_no"]}
        _row_edit(ops, x["lr_no"], fn)
    return ""

def _lr_unlink(n, ops):
    """LR se judi payment / kharcha / challan ka link hatao. Paisa hisab mein rehta hai."""
    return ""

def _bill_of(rows, n):
    """LR n jis bill mein hai, us bill wali LR (ya None)."""
    d = next((x for x in rows if _norm_no(x["lr_no"]) == n), None) or {}
    if (d.get("bill") or {}).get("inv_no"):
        return d
    k = _norm_no((d.get("billed_in") or {}).get("lr"))
    return next((x for x in rows if x.get("bill") and ((k and _norm_no(x["lr_no"]) == k) or
                 any(_norm_no(y.get("lr_no")) == n for y in x["bill"].get("rows") or [] if isinstance(y, dict)))), None)

def _lr_del(no, ops):
    """Ek LR hatao; bill mein ho to bill se bhi nikal jaata hai (akela LR ho to bill bhi)."""
    n = _norm_no(no); d = next((x for x in lr_all() if _norm_no(x["lr_no"]) == n), None)
    if not d:
        raise RuntimeError("ye LR ab list mein nahi hai")
    rows = _all_lr(); more = ""
    me = _row_get(d["lr_no"])
    if not me:
        raise RuntimeError("ye LR ab list mein nahi hai")
    ops.append((d["lr_no"], me))
    main = _bill_of(rows, n)
    if main:
        inv = str(main["bill"].get("inv_no", ""))
        more = f" Uska Bill {inv} bhi delete ho gaya." if _bill_drop(rows, main, n, ops) else f" Bill {inv} ab baaki LR ka hai."
    more += _lr_unlink(n, ops) or ""
    _row_del(d["lr_no"])
    return more

def _party_del(k, ops):
    p = json.loads(kv_get(PARTY_KEY) or "{}")
    if k not in p:
        raise RuntimeError("ye party ab list mein nahi hai")
    rec = p.pop(k); kv_set(PARTY_KEY, json.dumps(p, ensure_ascii=False))
    def back():
        q = json.loads(kv_get(PARTY_KEY) or "{}"); q.setdefault(k, rec); kv_set(PARTY_KEY, json.dumps(q, ensure_ascii=False))
    ops.append(back)
    return f"Party {rec.get('name', k)} delete ho gayi."

def _reg_del(v, ops):
    idx, no = v; rows = json.loads(kv_get(REG_KEY) or "[]")
    if not (0 <= idx < len(rows) and _norm_no(rows[idx].get("lr_no")) == _norm_no(no)):
        idx = next((i for i, r in enumerate(rows) if _norm_no(r.get("lr_no")) == _norm_no(no)), -1)
    if idx < 0:
        raise RuntimeError("ye entry ab register mein nahi hai")
    rec = rows.pop(idx); reg_manual_save(rows); st.session_state["rg_edit"] = None
    def back():
        rs = json.loads(kv_get(REG_KEY) or "[]"); rs.insert(min(idx, len(rs)), rec); reg_manual_save(rs)
    ops.append(back)
    return f"LR {rec.get('lr_no')} register se delete ho gayi."

def _undo_cb():
    ss = st.session_state; u = ss.pop("undo", None)
    if not u:
        return
    try:
        if u["lr"] and _row_get(u["lr"]):
            raise RuntimeError(f"LR {u['lr']} number se nayi LR ban chuki hai")
        _undo_ops(u["ops"]); ss["delmsg"] = ("success", "Wapas aa gaya.")
    except Exception as e:
        ss["undo"] = u; ss["delmsg"] = ("error", f"Wapas nahi aaya: {e}.")
    _fresh(); ss["_tbl_gen"] = ss.get("_tbl_gen", 0) + 1

def _delete_cb(kind, no):
    ss = st.session_state; ops = []; lr = ""
    try:
        if not _can_del():
            raise PermissionError("delete sirf Super Admin kar sakta hai")
        if kind == "bill":
            rows = _all_lr(); main = next((x for x in lr_all(True) if _norm_no(x["lr_no"]) == _norm_no(no) and x.get("bill")), None)
            if not main:
                raise RuntimeError("ye bill ab list mein nahi hai")
            msg = f"Bill {_bill_del(rows, main, ops)} delete ho gaya. Uske LR saved hain."
        elif kind == "party":
            msg = _party_del(no, ops)
            if ss.get("pt_pick") == no:
                ss["pt_pick"] = "__new__"; _pt_load_cb()
        elif kind == "reg":
            msg = _reg_del(no, ops)
        else:
            lr = str(no); msg = f"LR {no} delete ho gaya." + _lr_del(no, ops)
            if _norm_no(ss.get("edit_lr")) == _norm_no(no):
                reset_form()          # form mein khula tha - galti se dobara save na ho
    except Exception as e:
        try:   # beech mein ruka to jo badla tha use wapas karo
            _undo_ops(ops)
        except Exception:
            pass
        _fresh(); ss["delmsg"] = ("error", f"Delete nahi hua: {e}."); return
    _fresh()
    ss["undo"] = {"ops": ops, "msg": msg, "page": ss.get("page"), "lr": lr}
    ss["bill_lr"] = ss["b_for"] = None
    for k in ("b_pick", "lr_pick", "sb_pick", "b_open_no"):
        ss.pop(k, None)
    ss["lr_jump"] = ss["sb_jump"] = ""
    ss["_tbl_gen"] = ss.get("_tbl_gen", 0) + 1   # list ka purana selection hatao

def _del_msg():
    ss = st.session_state
    if "delmsg" in ss:
        k_, t_ = ss.pop("delmsg"); getattr(st, k_)(t_)
    u = ss.get("undo")
    if u and u["page"] != ss.get("page"):
        ss.pop("undo"); u = None
    if u:
        c1, c2 = st.columns([3, 1])
        c1.success("🗑️ " + u["msg"]); c2.button("↩️ Wapas laayein", key="undo_btn", on_click=_undo_cb, **_FULL)

def delete_ui(kind, no, label, note="", k=""):
    """Ek click = turant delete."""
    if _can_del():
        st.button(f"🗑️ {label} Delete karein", key=f"del_{kind}_{no}{k}", help=note or None, on_click=_delete_cb, args=(kind, no), **_FULL)

def _tbl_sig(df):
    """List badalte hi purana click hat jaaye - warna wahi line number doosri entry par lag jaata."""
    return f"{hashlib.md5(df.to_csv(index=False).encode('utf-8')).hexdigest()[:12]}_{st.session_state.get('_tbl_gen', 0)}"

def _click_wins(sel, jump, last):
    """List mein nayi line par click hua to upar likha purana number hata do."""
    ss = st.session_state
    if sel and sel != ss.get(last):
        ss[jump] = ""
    ss[last] = list(sel or [])

def _row_cb(ck, acts, which):
    c = st.session_state.get(ck)
    x = acts[c["row"]].get(which) if c and c["row"] < len(acts) else None
    if x and which == "d":
        _delete_cb(*x)
    elif x:
        x[0](*x[1])

def act_cols(df, acts, key):
    """Har line ke aakhir mein Edit aur Delete button. acts[i] = {"e": (function, args), "d": (kind, no)}, na ho to None."""
    sig = f"{key}_{_tbl_sig(df)}"
    if not HAS_BTN:
        return df, {}, sig
    df = df.copy(); cc = {}
    for w, h, lab in (("e", "Edit", "✏️ Edit"), ("d", "Delete", "🗑️ Delete")):
        if w == "d" and not _can_del() or not any(x and x.get(w) for x in acts):
            continue
        df[h] = [lab if x and x.get(w) else None for x in acts]
        cc[h] = st.column_config.ButtonColumn(h, width=92, type="secondary", key=f"{w}_{sig}", on_click=_row_cb, args=(f"{w}_{sig}", [x or {} for x in acts], w))
    return df, cc, sig

def pick_table(df, acts, key):
    acts = list(acts); d, cc, sig = act_cols(df, acts, key)
    if HAS_BTN:
        st.dataframe(d, hide_index=True, column_config=cc, key=sig, **_FULL)
        return
    try:      # purana Streamlit: chuni hui line ke button neeche
        ev = st.dataframe(d, hide_index=True, on_select="rerun", selection_mode="single-row", key=sig, **_FULL)
        s = list(ev.selection.rows) if ev is not None else []
    except TypeError:
        st.dataframe(d, hide_index=True, **_FULL); s = []
    x = acts[s[0]] if s and s[0] < len(acts) else None
    if x:
        c1, c2 = st.columns(2)
        if x.get("e"):
            c1.button("✏️ Edit", key="re_" + key, on_click=x["e"][0], args=x["e"][1], **_FULL)
        if x.get("d") and _can_del():
            c2.button("🗑️ Delete", key="rd_" + key, on_click=_delete_cb, args=x["d"], **_FULL)

def sel_table(df, acts, key):
    """Edit / Delete wali list jisme line par click karke bhi chun sakte hain. Chuni hui rows lautata hai."""
    st.caption(CLICK)
    try:
        d, cc, sig = act_cols(df, list(acts), key)
        ev = st.dataframe(d, hide_index=True, on_select="rerun", selection_mode="single-row", key=sig, column_config=cc, **_FULL)
        return list(ev.selection.rows) if ev is not None else []
    except TypeError:   # bahut purana Streamlit
        st.dataframe(df, hide_index=True, **_FULL)
        return []

def A_lr(r):
    return {"e": (edit_lr_cb, (r,)), "d": ("lr", str(r["lr_no"]))} if r else None

def A_bill(r):
    return {"e": (open_bill_cb, (r["lr_no"],)), "d": ("bill", str(r["lr_no"]))}

def _pt_edit_cb(k):
    ss = st.session_state; ss["pt_pick"] = k; _pt_load_cb()
    ss["delmsg"] = ("info", f"✏️ {ss.get('pt_name') or 'Party'}: neeche form mein khul gayi hai. Badalkar Save karein.")

def A_party(k):
    return {"e": (_pt_edit_cb, (k,)), "d": ("party", k)}

def _reg_edit_cb(r):
    ss = st.session_state; ss["rg_edit"] = r["idx"]
    try:
        ss["rg_date"] = dt.date.fromisoformat(r["date"])
    except ValueError:
        pass
    for k, f in (("rg_lr", "lr_no"), ("rg_cnor", "consignor"), ("rg_cnee", "consignee"), ("rg_frm", "frm"), ("rg_place_to", "to"), ("rg_truck", "truck")):
        ss[k] = str(r.get(f, "") or "")
    ss["delmsg"] = ("info", f"✏️ LR {r.get('lr_no')}: form mein khul gayi hai. Badalkar 'Badlav save karein' dabayein.")

def _reg_put(rows, new):
    """Edit chal raha ho to wahi entry badlo, warna nayi jodo."""
    ed = st.session_state.get("rg_edit")
    if ed is not None and 0 <= ed < len(rows):
        rows[ed] = {**rows[ed], **{k: v for k, v in new.items() if k not in ("branch", "br")}}
    else:
        rows.append(new)

def A_regs(rows):
    by = {_norm_no(x["lr_no"]): x for x in lr_all()}
    return [{"e": (_reg_edit_cb, (dict(r),)), "d": ("reg", (r["idx"], str(r["lr_no"])))} if r.get("src") == "Form" else A_lr(by.get(_norm_no(r["lr_no"]))) for r in rows]

# ===================== REPORTS: PDF + EXCEL =====================
# Har report wahi data dikhati hai jo software mein pehle se hai. table = {"title", "heads": [(naam, chaudai, kism)], "rows", "total"}
# kism: t = likha hua, d = date, c = beech mein, n = ginti, r = rakam. total = True ho to n / r ka jod neeche.
_XL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

def _rk_txt(v, k):
    if v is None or v == "":
        return ""
    if isinstance(v, dt.date):
        return v.strftime("%d-%m-%Y")
    if k == "r" and isinstance(v, (int, float)):
        return inr(v)
    if k == "n" and isinstance(v, (int, float)):
        return f"{v:,.3f}".rstrip("0").rstrip(".") if v % 1 else f"{int(v)}"
    return re.sub(r"\s*\n\s*", ", ", str(v)).replace("→", "-").replace("₹", "Rs ").replace("–", "-").replace("\u200b", "").strip()

def _rk_total(t):
    out = []
    for i, (_h, _w, k) in enumerate(t["heads"]):
        vs = [r[i] for r in t["rows"] if isinstance(r[i], (int, float))]
        out.append(round(sum(vs), 2) if k in "nr" and vs and _h not in t.get("nosum", ()) else "")
    if out and out[0] == "":
        out[0] = "TOTAL"
    return out

def _rk_head():
    g = lambda k: str(cfg(k) or "").strip()
    return g("COMPANY_NAME"), re.sub(r"\s*\n\s*", ", ", g("COMPANY_ADDRESS")), " | ".join(x for x in (f"GSTIN: {g('GSTIN')}" if g("GSTIN") else "", f"Mob: {g('MOBILES')}" if g("MOBILES") else "") if x)

def _rk_uni(items):
    """Hindi / Gujarati likhawat: har alag shabd-samuh ek chhote page par, font ek hi baar. items = [(html, chaudai, unchai)]"""
    try:
        import pymupdf as mu
    except ImportError:
        import fitz as mu
    buf = io.BytesIO(); wr = mu.DocumentWriter(buf)
    for h, w, ht in items:
        rc = mu.Rect(0, 0, w, ht + 2); dev = wr.begin_page(rc); t = mu.Story(h, user_css="body{margin:0;padding:0}", em=8); t.place(mu.Rect(0, 2, w, ht + 2)); t.draw(dev); wr.end_page()
    wr.close(); d = mu.open("pdf", buf.getvalue())
    return mu, d

@st.cache_data(ttl=900, max_entries=30, show_spinner=False)
def _rk_pdf(head, title, sub, tables, metrics):
    from html import escape
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas
    wide = max(sum(h[1] for h in t["heads"]) for t in tables) > 560
    W, H = (842, 595) if wide else (595, 842)
    M, SZ, LH = 24, 7.8, 10.2
    buf = io.BytesIO(); C = canvas.Canvas(buf, pagesize=(W, H)); C.setTitle(title); S_ = {"y": 0.0, "n": 0}; late, wm, lm = [], {}, {}
    DARK, SOFT, ZEB, LINE = (.17, .24, .36), (.88, .91, .95), (.97, .975, .985), (.72, .75, .8)
    def lat(s):
        if s not in lm:
            lm[s] = all(ord(ch) < 256 for ch in s)
        return lm[s]
    def tw(s, sz, b):
        k = (s, sz, b)
        if k not in wm:
            wm[k] = stringWidth(s, "Helvetica-Bold" if b else "Helvetica", sz) if lat(s) else len(s) * sz * .56
        return wm[k]
    def wrap(s, w, sz, b):
        if not s or tw(s, sz, b) <= w:
            return [s]
        out, cur = [], ""
        for word in s.split(" "):
            if tw((cur + " " + word).strip(), sz, b) <= w:
                cur = (cur + " " + word).strip(); continue
            if cur:
                out.append(cur)
            while tw(word, sz, b) > w and len(word) > 1:      # lamba shabd tod do
                k = len(word) - 1
                while k > 1 and tw(word[:k], sz, b) > w:
                    k -= 1
                out.append(word[:k]); word = word[k:]
            cur = word
        return out + ([cur] if cur else [])
    def put(x, y, w, lines, sz, b=False, al="l", col=(0, 0, 0)):
        """y = pehli line ka upar"""
        if all(map(lat, lines)):
            C.setFillColorRGB(*col); C.setFont("Helvetica-Bold" if b else "Helvetica", sz)
            for i, s in enumerate(lines):
                k = tw(s, sz, b); C.drawString(x if al == "l" else x + (w - k) / 2 if al == "c" else x + w - k, H - (y + sz + i * sz * 1.3), s)
        else:
            late.append((S_["n"] - 1, x, y - 1, (f'<p style="margin:0;font-family:sans-serif;font-size:{sz}px;line-height:1.15;{"font-weight:bold;" if b else ""}text-align:{dict(l="left", c="center", r="right")[al]};color:rgb({",".join(str(int(v * 255)) for v in col)})">{escape(" ".join(lines))}</p>', round(w, 1), round(len(lines) * sz * 1.35 + 6, 1))))
    def box(x, y, w, h, fill=None, line=LINE):
        C.setStrokeColorRGB(*line); C.setLineWidth(.5)
        if fill:
            C.setFillColorRGB(*fill)
        C.rect(x, H - y - h, w, h, stroke=1, fill=1 if fill else 0)
    def close():
        if S_["n"]:
            put(M, H - 20, W - 2 * M, [f"Page {S_['n']}"], 7, al="r", col=(.4, .4, .4)); put(M, H - 20, W - 2 * M, [title], 7, col=(.4, .4, .4)); C.showPage()
    def page():
        close(); S_["n"] += 1; S_["y"] = 22
    page()
    put(M, S_["y"], W - 2 * M, [head[0].upper()], 17, True, "c", DARK); S_["y"] += 24
    for s in head[1:]:
        if s:
            ls = wrap(s, W - 2 * M, 8, False); put(M, S_["y"], W - 2 * M, ls, 8, al="c"); S_["y"] += 11 * len(ls)
    S_["y"] += 5; box(M, S_["y"], W - 2 * M, 21, DARK, DARK)
    put(M + 7, S_["y"] + 4, (W - 2 * M) * .6, [title.upper()], 11, True, col=(1, 1, 1)); put(M + (W - 2 * M) * .5, S_["y"] + 5, (W - 2 * M) * .5 - 7, wrap(sub, (W - 2 * M) * .5 - 7, 9, True)[:1], 9, True, "r", (1, 1, 1)); S_["y"] += 27
    if metrics:
        w = (W - 2 * M) / len(metrics)
        for i, (a, v) in enumerate(metrics):
            box(M + i * w, S_["y"], w, 31, SOFT); put(M + i * w, S_["y"] + 4, w, [str(a)], 7.5, al="c"); put(M + i * w, S_["y"] + 14, w, [v if isinstance(v, str) else "Rs " + inr(v)], 11, True, "c", (.72, .1, .1) if not isinstance(v, str) and v < 0 else (0, 0, 0))
        S_["y"] += 38
    for t in tables:
        hs = t["heads"]; k = (W - 2 * M) / sum(h[1] for h in hs); ws = [h[1] * k for h in hs]; sz = SZ if k >= .8 else max(5.8, SZ * k / .8); lh = sz * 1.31      # bahut column = chhote akshar
        need = [tw("00-00-0000", sz, False) + 6.5 if h[2] == "d" else 0 for h in hs]; short = sum(max(0, n - w) for n, w in zip(need, ws)); free = sum(w for n, w, h in zip(need, ws, hs) if h[2] == "t") or 1      # date ek hi line mein
        ws = [max(n, w) if n else w - short * w / free if h[2] == "t" else w for n, w, h in zip(need, ws, hs)]; al = [dict(r="r", n="r", d="c", c="c").get(h[2], "l") for h in hs]
        def header():
            ls = [wrap(h[0], w - 5, sz, True) for h, w in zip(hs, ws)]; hh = max(map(len, ls)) * lh + 6; x = M
            for l_, w in zip(ls, ws):
                box(x, S_["y"], w, hh, DARK); put(x + 2.5, S_["y"] + 2.5, w - 5, l_, sz, True, "c", (1, 1, 1)); x += w
            S_["y"] += hh
        if S_["y"] > H - 95:
            page()
        if t.get("title"):
            put(M, S_["y"], W - 2 * M, [t["title"]], 10, True, col=DARK); S_["y"] += 16
        header()
        body = [(r, False) for r in t["rows"]] + ([(_rk_total(t), True)] if t.get("total") and t["rows"] else [])
        if not t["rows"]:
            put(M, S_["y"] + 5, W - 2 * M, ["Is samay mein koi entry nahi."], 8.5); S_["y"] += 20
        for n, (r, tot) in enumerate(body):
            ls = [wrap(_rk_txt(v, h[2]), w - 5, sz, tot) for v, h, w in zip(r, hs, ws)]; hh = max(max(map(len, ls)), 1) * lh + 4.5
            if S_["y"] + hh > H - 30:
                page(); header()
            x = M
            for i, (l_, w) in enumerate(zip(ls, ws)):
                box(x, S_["y"], w, hh, SOFT if tot else ZEB if n % 2 else None)
                put(x + 2.5, S_["y"] + 1.5, w - 5, l_, sz, tot, al[i], (.72, .1, .1) if hs[i][2] == "r" and isinstance(r[i], (int, float)) and r[i] < 0 else (0, 0, 0)); x += w
            S_["y"] += hh
        S_["y"] += 13
    close(); C.save()
    if not late:
        return buf.getvalue()
    uq = list(dict.fromkeys(x[3] for x in late)); mu, src = _rk_uni(uq); ix = {u: i for i, u in enumerate(uq)}; doc = mu.open("pdf", buf.getvalue())
    for pn, x, y, it in late:
        if ix[it] < src.page_count:
            doc[pn].show_pdf_page(mu.Rect(x, y, x + it[1], y + it[2] + 2), src, ix[it])
    try:
        doc.subset_fonts()
    except Exception:
        pass
    return doc.tobytes(garbage=3, deflate=True)

@st.cache_data(ttl=900, max_entries=30, show_spinner=False)
def _rk_xlsx(head, title, sub, tables, metrics):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as GL
    s_ = Side(style="thin", color="B5BBC6"); bx = Border(left=s_, right=s_, top=s_, bottom=s_); F = lambda **k: Font(name="Arial", **k)
    wb = Workbook(); wb.remove(wb.active); used = set()
    def text(c, v):
        c.value = v
        if isinstance(v, str):
            c.data_type = "s"      # naam formula na ban jaaye
    for t in tables:
        nm = re.sub(r"[\[\]:*?/\\']", " ", t.get("sheet") or t.get("title") or title)[:28].strip() or "Report"; b, i = nm, 2
        while nm.lower() in used:
            nm = f"{b[:25]} {i}"; i += 1
        used.add(nm.lower()); ws = wb.create_sheet(nm); hs = t["heads"]; nc = max(len(hs), 2)
        top = [(head[0].upper(), 15, True), (head[1], 9, False), (head[2], 9, False), (f"{title.upper()}   ({sub})" if sub else title.upper(), 11.5, True)] + ([(t["title"], 10.5, True)] if t.get("title") and t["title"].upper() != title.upper() else [])
        for r, (v, sz, bold) in enumerate(top, 1):
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=nc); c = ws.cell(r, 1); text(c, v); c.font = F(size=sz, bold=bold); c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.row_dimensions[r].height = 24 if r == 1 else 17
        r0 = len(top) + 1
        for i, (h, w, _k) in enumerate(hs, 1):
            c = ws.cell(r0, i); text(c, h); c.font = F(size=10, bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="2B3D5C"); c.border = bx; c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.column_dimensions[GL(i)].width = max(9, w / 5.2)
        ws.row_dimensions[r0].height = 30
        n = r0
        for row in t["rows"]:
            n += 1
            for i, v in enumerate(row, 1):
                k = hs[i - 1][2]; c = ws.cell(n, i); text(c, None if v == "" else v); c.border = bx; c.font = F(size=10)
                c.alignment = Alignment(vertical="center", wrap_text=k == "t", horizontal="center" if k in "cd" else "right" if k in "nr" else None)
                c.number_format = {"r": "#,##0.00", "n": "#,##0.###", "d": "dd-mm-yyyy"}.get(k, "@")
                if k == "n" and isinstance(v, (int, float)) and not v % 1:
                    c.number_format = "#,##0"
        if t.get("total") and t["rows"]:
            for i, v in enumerate(_rk_total(t), 1):
                c = ws.cell(n + 1, i); c.border = bx; c.font = F(size=10, bold=True); c.fill = PatternFill("solid", fgColor="E1E7F0")
                if isinstance(v, (int, float)):
                    c.value = f"=SUM({GL(i)}{r0 + 1}:{GL(i)}{n})"; c.number_format = "#,##0.00" if hs[i - 1][2] == "r" else "#,##0.###" if v % 1 else "#,##0"
                elif v:
                    text(c, v)
        ws.freeze_panes = f"A{r0 + 1}"; ws.page_setup.paperSize = 9; ws.page_setup.orientation = "landscape" if len(hs) > 7 else "portrait"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0; ws.sheet_properties.pageSetUpPr.fitToPage = True; ws.print_title_rows = f"{r0}:{r0}"
        if t["rows"]:
            ws.auto_filter.ref = f"A{r0}:{GL(len(hs))}{n}"
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()

def rk_buttons(title, sub, tables, metrics=(), key="rk", xl=True):
    """PDF + Excel download button."""
    fn = re.sub(r"[\s\\/:*?\"<>|&%#.,()=]+", "_", f"{title}_{sub}").strip("_")[:90]; cs = st.columns(2) if xl else [st]
    a = (_rk_head(), title, sub, tables, tuple(metrics))
    try:
        cs[0].download_button("📄 PDF download karein", _rk_pdf(*a), file_name=fn + ".pdf", mime="application/pdf", type="primary", key=key + "_pdf", **_FULL)
    except Exception as e:
        cs[0].error(f"PDF nahi bani: {e}")
    if xl:
        cs[1].download_button("📥 Excel download karein", _rk_xlsx(*a), file_name=fn + ".xlsx", mime=_XL, key=key + "_xl", **_FULL)

def rk_show(title, sub, tables, metrics=(), key="rk"):
    """Report screen par + PDF / Excel button."""
    if metrics:
        for c, (n, v) in zip(st.columns(len(metrics)), metrics):
            c.metric(n, v if isinstance(v, str) else f"₹ {inr(v)}")
    rk_buttons(title, sub, tables, metrics, key)
    for i, t in enumerate(tables):
        if t.get("title"):
            st.markdown(f"**{t['title']}**")
        if not t["rows"]:
            st.info("Is samay mein koi entry nahi."); continue
        rows = t["rows"] + ([_rk_total(t)] if t.get("total") else [])
        st.dataframe(pd.DataFrame([[_rk_txt(v, h[2]) for v, h in zip(r, t["heads"])] for r in rows], columns=[h[0] for h in t["heads"]]), hide_index=True, key=f"{key}_{i}", **_FULL)

def rk_df_table(df, title="", total=True):
    """DataFrame se report table: number wale khaane = rakam."""
    hs = []
    for c in df.columns:
        num_ = pd.api.types.is_numeric_dtype(df[c]); ln = max([len(str(c))] + [min(len(_rk_txt(v, "r" if num_ else "t")), 34) for v in df[c]])
        hs.append((str(c), max(38, ln * 4.6), ("n" if pd.api.types.is_integer_dtype(df[c]) else "r") if num_ else "t"))
    return {"title": title, "nosum": ("Din",), "heads": hs, "rows": [[None if v is None or v != v else v.item() if hasattr(v, "item") else v for v in r] for r in df.itertuples(index=False)], "total": total and any(h[2] in "nr" for h in hs)}

def _rk_ft(r):
    return re.sub(r"[^a-z]", "", str(r.get("ftype") or "").lower())

def _rk_tot(r):
    return round(float(lr_totals(r)["gross"]), 2)

def _rk_got(r):
    """LR par mila paisa: advance; Paid LR = poora."""
    a = num(r.get("advance"))
    return max(a, _rk_tot(r)) if _rk_ft(r) in ("paid", "prepaid") else a

def _rk_goods(r):
    d = str(r.get("descr") or "").strip()
    return d or ", ".join(dict.fromkeys(str(i.get("descr") or "").strip() for i in r.get("items") or [] if str(i.get("descr") or "").strip()))

def _rk_pk(r):
    return sum(num(i.get("packages")) for i in r.get("items") or []) if r.get("items") else num(r.get("packages"))

def _rk_no(r):
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", str(r.get("lr_no") or ""))]

def _rk_period(key, first="Is mahina", every=False):
    """(kab se, kab tak) - na bane to None"""
    today = dt.date.today(); fy0 = today.year - (today.month < 4)
    o = ["Is mahina", "Mahina chunein", "Financial year", "Apni dates"] + (["Shuru se aaj tak"] if every else [])
    m = st.radio("Kis samay ki report?", o, index=o.index(first), horizontal=True, key=key + "m")
    if m == "Is mahina":
        return today.replace(day=1), today
    if m == "Mahina chunein":
        ms = [dt.date(today.year + (today.month - 1 - k) // 12, (today.month - 1 - k) % 12 + 1, 1) for k in range(36)]
        a = st.selectbox("Mahina", ms, format_func=lambda x: x.strftime("%B %Y"), key=key + "mm")
        return a, dt.date(a.year + a.month // 12, a.month % 12 + 1, 1) - dt.timedelta(days=1)
    if m == "Financial year":
        y = st.selectbox("Financial year", [fy0 - k for k in range(5)], format_func=lambda y: f"{y}-{str(y + 1)[2:]}", key=key + "fy")
        return dt.date(y, 4, 1), dt.date(y + 1, 3, 31)
    if m == "Apni dates":
        c1, c2 = st.columns(2)
        a = c1.date_input("Kab se", value=today.replace(day=1), format="DD-MM-YYYY", key=key + "a"); z = c2.date_input("Kab tak", value=today, format="DD-MM-YYYY", key=key + "z")
        if z < a:
            st.error("'Kab tak' ki date 'Kab se' ke baad honi chahiye."); return None
        return a, z
    return dt.date(2000, 1, 1), dt.date(2100, 1, 1)

def _rk_sub(p):
    return "Shuru se aaj tak" if p[0].year == 2000 else f"{p[0]:%d-%m-%Y} se {p[1]:%d-%m-%Y}"

def _rk_iso(x):
    try:
        return dt.date.fromisoformat(str(x)[:10])
    except ValueError:
        return None

# ---------- LR list ----------
def _rk_nb(t):
    """LR ka baaki = total - advance"""
    if not False:
        return t
    ix = [i for i, h in enumerate(t["heads"]) if h[0] != "Baaki Rs"]
    return {**t, "heads": [("LR par mila Rs" if h[0] == "Mila Rs" else h[0], *h[1:]) for h in t["heads"] if h[0] != "Baaki Rs"], "rows": [[r[i] for i in ix] for r in t["rows"]]}

def rk_lr_table(rows, title="LR list"):
    return _rk_nb({"title": title, "total": True, "heads": [("Date", 54, "d"), ("LR No", 48, "t"), ("Consignor", 116, "t"), ("Consignee", 118, "t"), ("From", 62, "t"), ("To", 62, "t"), ("Truck", 66, "t"), ("Maal", 84, "t"), ("Pkgs", 34, "n"), ("Weight", 46, "t"),
            ("Bhada type", 42, "c"), ("Total Rs", 62, "r"), ("Mila Rs", 58, "r"), ("Baaki Rs", 62, "r")],
            "rows": [[_lr_date(r) or "", str(r["lr_no"]), r.get("consignor", ""), r.get("consignee", ""), r.get("frm", ""), r.get("to", ""), str(r.get("truck") or "").upper(), _rk_goods(r), _rk_pk(r), wtxt(r), str(r.get("ftype") or ""),
                      _rk_tot(r), _rk_got(r), round(_rk_tot(r) - _rk_got(r), 2)] for r in sorted(rows, key=lambda r: (_lr_date(r) or dt.date.max, _rk_no(r)))]})

def rk_lr_day(rows):
    by, bm = {}, {}
    for r in rows:
        d = _lr_date(r)
        if d:
            for g, k in ((by, d), (bm, d.replace(day=1))):
                x = g.setdefault(k, [0, 0.0, 0.0]); x[0] += 1; x[1] += _rk_tot(r); x[2] += _rk_got(r)
    H = lambda n, k: [(n, 90, k), ("LR", 50, "n"), ("Total Rs", 100, "r"), ("Mila Rs", 100, "r"), ("Baaki Rs", 100, "r")]
    f = lambda v: [v[0], round(v[1], 2), round(v[2], 2), round(v[1] - v[2], 2)]
    return [_rk_nb(t) for t in [{"title": "Month-wise", "total": True, "heads": H("Mahina", "t"), "rows": [[k.strftime("%B %Y")] + f(v) for k, v in sorted(bm.items())]},
            {"title": "Day-wise", "total": True, "heads": H("Date", "d"), "rows": [[k] + f(v) for k, v in sorted(by.items())]}]]

def rk_lr_pdf(rows, a, z, key="rklr"):
    """Purani LR report ke saath PDF button."""
    rk_buttons("LR Report", _rk_sub((a, z)), rk_lr_day(rows) + [rk_lr_table(rows)], (), key, xl=False)

def rk_reg_pdf(rows, period, key="rkreg"):
    rk_buttons("LR Register", period, [{"title": "", "heads": [("SN", 26, "n"), ("Date", 54, "d"), ("LR No", 56, "t"), ("Consignor", 150, "t"), ("Consignee", 150, "t"), ("From", 76, "t"), ("To", 76, "t"), ("Truck No", 74, "t")],
                "rows": [[i + 1, _rk_iso(r.get("date")) or str(r.get("date") or ""), str(r.get("lr_no", "")), r.get("consignor", ""), r.get("consignee", ""), r.get("frm", ""), r.get("to", ""), str(r.get("truck") or "").upper()] for i, r in enumerate(rows)]}], (), key, xl=False)

# ---------- Invoice report ----------
def _rk_calc(b):
    """(rakam GST ke bina, GST, GST kaun bharega, bill total)"""
    rate, _i, taxable, tax, grand = tax_calc(b); m = tax_mode(b.get("tax")); return round(taxable, 2), round(tax, 2) if m.startswith("FCM") else 0.0, "" if m == "NONE" or not rate else f"RCM {rate:g}%" if m.startswith("RCM") else f"{rate:g}%", round(grand, 2)

def _rk_blrs(r, b):
    return [str(x) for x in (b.get("lrs") or [y.get("lr_no") for y in b.get("rows") or b.get("lines") or [] if isinstance(y, dict)]) if str(x or "").strip()] or [str(r["lr_no"])]

def rk_invoice():
    st.subheader("🧾 Invoice Report")
    p = _rk_period("rki_")
    if not p:
        return
    rows = [(r, r["bill"], _rk_iso(r["bill"].get("inv_date")) or _lr_date(r)) for r in lr_all(True) if (r.get("bill") or {}).get("inv_no")]
    rows = sorted([x for x in rows if x[2] and p[0] <= x[2] <= p[1]], key=lambda x: (x[2], _rk_no({"lr_no": x[1]["inv_no"]})))
    ps = {}
    for _r, b, _d in rows:
        ps.setdefault(_pkey(b.get("buyer")), str(b.get("buyer") or "").strip())
    who = st.selectbox("Party", [""] + sorted(ps, key=lambda k: ps[k].lower()), key="rki_p", format_func=lambda k: ps.get(k, "Sabhi party"))
    if who:
        rows = [x for x in rows if _pkey(x[1].get("buyer")) == who]
    T, by, bm = [], {}, {}
    for r, b, d in rows:
        amt, gst, how, tot = _rk_calc(b); T.append([str(b["inv_no"]), d, str(b.get("buyer") or ""), str(b.get("buyer_gstin") or ""), ", ".join(_rk_blrs(r, b)), amt, gst, how, tot])
        for g, k in ((by, _pkey(b.get("buyer"))), (bm, d.replace(day=1))):
            x = g.setdefault(k, [0, 0.0, 0.0, 0.0]); x[0] += 1; x[1] += amt; x[2] += gst; x[3] += tot
    f = lambda v: [v[0]] + [round(y, 2) for y in v[1:]]
    H = [("Bill", 45, "n"), ("Rakam Rs", 90, "r"), ("GST Rs", 80, "r"), ("Bill Total Rs", 95, "r")]
    ts = [{"title": "Invoice list", "total": True, "heads": [("Invoice No", 66, "t"), ("Date", 54, "d"), ("Party (Bill to)", 150, "t"), ("GSTIN", 92, "t"), ("LR No", 96, "t"), ("Rakam Rs", 74, "r"), ("GST Rs", 62, "r"), ("GST", 58, "c"), ("Bill Total Rs", 78, "r")], "rows": T},
          {"title": "Party-wise", "total": True, "heads": [("Party", 220, "t")] + H, "rows": [[ps[k]] + f(v) for k, v in sorted(by.items(), key=lambda x: -x[1][3])]},
          {"title": "Month-wise", "total": True, "heads": [("Mahina", 220, "t")] + H, "rows": [[k.strftime("%B %Y")] + f(v) for k, v in sorted(bm.items())]}]
    rk_show("Invoice Report" + (f" - {ps[who]}" if who else ""), _rk_sub(p), ts if T else ts[:1], (("Kul bill", str(len(T))), ("Rakam (bina GST)", round(sum(x[5] for x in T), 2)), ("GST", round(sum(x[6] for x in T), 2)), ("Bill Total", round(sum(x[8] for x in T), 2))), "rki")
    if any(str(x[7]).startswith("RCM") for x in T):
        st.caption("RCM wala GST party khud bharti hai, isliye wo Bill Total mein nahi juda.")

# ---------- Consignor / Consignee ledger aur party-wise baaki ----------
def _rk_payer(r):
    return str(r.get("consignee" if _rk_ft(r) == "topay" else "consignor") or r.get("consignor") or r.get("consignee") or "").strip()

def _rk_book():
    """Har entry: party, date, LR/Bill, vivran, rakam (Dr), mila (Cr). Bill bana ho to bill wali party aur bill ki rakam, warna To Pay = consignee, baaki = consignor."""
    rows = lr_all(True); ent, billed = [], {}
    for r in rows:
        b = r.get("bill") or {}
        if not b.get("inv_no"):
            continue
        amt, _g, _h, tot = _rk_calc(b); ls = [x for x in b.get("lines") or b.get("rows") or [] if isinstance(x, dict)]
        w = {_norm_no(x.get("lr_no")): num(x.get("amount")) for x in ls}; nos = _rk_blrs(r, b)
        for n in nos:
            k = _norm_no(n); billed[k] = {"party": str(b.get("buyer") or "").strip(), "inv": str(b["inv_no"]), "amt": round(tot * w[k] / sum(w.values()), 2) if sum(w.values()) and k in w else round(tot / len(nos), 2)}
        ent.append({"party": str(b.get("buyer") or "").strip(), "date": _rk_iso(b.get("inv_date")) or _lr_date(r) or dt.date.today(), "o": 0, "no": f"Bill {b['inv_no']}", "txt": "LR " + ", ".join(nos), "dr": tot, "cr": 0.0})
        if num(b.get("amt_recd")):
            ent.append({"party": str(b.get("buyer") or "").strip(), "date": _rk_iso(b.get("inv_date")) or _lr_date(r) or dt.date.today(), "o": 2, "no": f"Bill {b['inv_no']}", "txt": "Bill par mila", "dr": 0.0, "cr": num(b["amt_recd"])})
    for r in rows:
        k = _norm_no(r["lr_no"]); b = billed.get(k); d = _lr_date(r) or dt.date.today(); due = b["amt"] if b else _rk_tot(r); who = b["party"] if b else _rk_payer(r)
        way = f"{r.get('frm', '')} - {r.get('to', '')}".strip(" -"); txt = " | ".join(x for x in (way, str(r.get("truck") or "").upper(), _rk_goods(r)) if x)
        if not b and due:
            ent.append({"party": who, "date": d, "o": 0, "no": f"LR {r['lr_no']}", "txt": txt, "dr": due, "cr": 0.0})
        got = max(num(r.get("advance")), due) if _rk_ft(r) in ("paid", "prepaid") else num(r.get("advance"))
        if got:
            ent.append({"party": who, "date": d, "o": 1, "no": f"LR {r['lr_no']}", "txt": "Bhada mila (Paid)" if _rk_ft(r) in ("paid", "prepaid") else "LR par advance mila", "dr": 0.0, "cr": got})
    return rows, ent, billed

def _rk_names(rows, role):
    out = {}
    for r in rows:
        for n in ([r.get("consignor")] if role != "Consignee" else []) + ([r.get("consignee")] if role != "Consignor" else []) + ([(r.get("bill") or {}).get("buyer")] if role == "Sabhi party" else []):
            if str(n or "").strip():
                out.setdefault(_pkey(n), str(n).strip())
    return out

def rk_ledger():
    st.subheader("📗 Consignor / Consignee Ledger")
    role = st.radio("Kiska ledger?", ["Consignor", "Consignee", "Sabhi party"], horizontal=True, key="rkl_r")
    rows, ent, billed = _rk_book(); names = _rk_names(rows, role)
    if not names:
        st.info("Abhi koi party kisi saved LR mein nahi hai."); return
    if st.session_state.get("rkl_p") not in names:
        st.session_state["rkl_p"] = None
    pk = st.selectbox("Party chunein", sorted(names, key=lambda k: names[k].lower()), index=None, key="rkl_p", format_func=lambda k: names.get(k, ""), placeholder="Naam type karke dhoondhein")
    p = _rk_period("rkl_", "Financial year", True)
    if not pk or not p:
        return
    mine = [e for e in ent if _pkey(e["party"]) == pk]
    if st.checkbox("Jin LR ka bhada doosri party degi wo bhi dikhayein (rakam nahi judegi)", value=True, key="rkl_e"):
        for r in rows:
            b = billed.get(_norm_no(r["lr_no"])); who = b["party"] if b else _rk_payer(r)
            if _pkey(who) != pk and pk in (_pkey(r.get("consignor")), _pkey(r.get("consignee"))):
                mine.append({"date": _lr_date(r) or dt.date.today(), "o": 0, "no": f"LR {r['lr_no']}", "txt": f"{r.get('frm', '')} - {r.get('to', '')} | Bhada {who} dega", "dr": 0.0, "cr": 0.0})
    mine.sort(key=lambda e: (e["date"], e["o"], e["no"]))
    op = bal = round(sum(e["dr"] - e["cr"] for e in mine if e["date"] < p[0]), 2); T = [["", "", "Opening balance", None, None, op]] if p[0].year > 2000 else []
    for e in mine:
        if p[0] <= e["date"] <= p[1]:
            bal = round(bal + e["dr"] - e["cr"], 2); T.append([e["date"], e["no"], e["txt"], e["dr"] or None, e["cr"] or None, bal])
    dr, cr = (round(sum(x[i] or 0 for x in T), 2) for i in (3, 4))
    rk_show(f"Ledger - {names[pk]}", _rk_sub(p), [{"title": "", "sheet": "Ledger", "total": True, "nosum": ("Baaki Rs",), "heads": [("Date", 54, "d"), ("LR / Bill", 74, "t"), ("Vivran", 210, "t"), ("Rakam Rs (Dr)", 74, "r"), ("Mila Rs (Cr)", 74, "r"), ("Baaki Rs", 74, "r")], "rows": T}],
            (("Opening", op), ("Rakam", dr), ("Mila", cr), ("Lena baaki" if bal >= 0 else "Party ka jama", abs(bal))), "rkl")
    st.caption("Baaki mein minus (-) ka matlab party ka paisa jama hai. Bill bana ho to bill wali party ka naam aur bill ki rakam, warna To Pay LR consignee ka aur baaki LR consignor ka. Mila = LR ka advance aur Paid LR (baad mein aaya payment is software mein likha nahi jaata).")

def rk_due():
    st.subheader("👥 Party-wise baaki")
    _rows, ent, _b = _rk_book(); g = {}
    for e in ent:
        x = g.setdefault(_pkey(e["party"]), [e["party"] or "(naam nahi likha)", 0.0, 0.0]); x[1] += e["dr"]; x[2] += e["cr"]
    only = st.checkbox("Sirf jinse paisa baaki hai", value=True, key="rkd_o")
    T = sorted([[x[0], round(x[1], 2), round(x[2], 2), round(x[1] - x[2], 2)] for x in g.values() if not only or x[1] - x[2] > .5], key=lambda x: -x[3])
    rk_show("Party-wise baaki", f"{dt.date.today():%d-%m-%Y} tak", [{"title": "", "sheet": "Party baaki", "total": True, "heads": [("Party", 240, "t"), ("Kul rakam Rs", 95, "r"), ("Mil chuka Rs", 95, "r"), ("Baaki Rs", 95, "r")], "rows": T}], (("Party", str(len(T))), ("Kul baaki", round(sum(x[3] for x in T), 2))), "rkd")
    st.caption("Bill bana ho to bill wali party ka naam aur bill ki rakam, warna To Pay LR consignee ka aur baaki LR consignor ka. Mila = LR ka advance aur Paid LR (baad mein aaya payment is software mein likha nahi jaata).")

# ---------- Truck-wise ----------
def _rk_trucks(r):
    """{key: naam}"""
    return {re.sub(r"[^A-Z0-9]", "", str(x).upper()): str(x).strip().upper() for x in [r.get("truck")] if re.sub(r"[^A-Z0-9]", "", str(x).upper())}

def rk_truck():
    st.subheader("🚛 Truck-wise Report")
    p = _rk_period("rkt_")
    if not p:
        return
    rows = [r for r in lr_all() if _lr_date(r) and p[0] <= _lr_date(r) <= p[1]]; g, nm = {}, {}
    for r in rows:
        for k, n in (_rk_trucks(r) or {"": "(truck nahi likha)"}).items():
            nm.setdefault(k, n); g.setdefault(k, []).append(r)
    tk = st.selectbox("Truck", ["*"] + sorted(k for k in g if k), key="rkt_t", format_func=lambda k: "Sabhi truck" if k == "*" else nm.get(k, k))
    if tk != "*" and tk in g:
        L = g[tk]; t = rk_lr_table(L, "")
        rk_show(f"Truck Report - {nm[tk]}", _rk_sub(p), [t], (("LR", str(len(L))), ("Total", round(sum(map(_rk_tot, L)), 2)), ("LR par mila", round(sum(map(_rk_got, L)), 2)), ("Baaki", round(sum(_rk_tot(r) - _rk_got(r) for r in L), 2))), "rkt1"); return
    T = [[nm[k], len(v), _rk_pk_sum(v), ", ".join(dict.fromkeys(str(r.get("to") or "").strip() for r in v if r.get("to"))), max(map(_lr_date, v)), round(sum(map(_rk_tot, v)), 2), round(sum(map(_rk_got, v)), 2), round(sum(_rk_tot(r) - _rk_got(r) for r in v), 2)] for k, v in sorted(g.items(), key=lambda x: (x[0] == "", x[0]))]
    rk_show("Truck-wise Report", _rk_sub(p), [_rk_nb({"title": "", "sheet": "Truck-wise", "total": True, "heads": [("Truck", 84, "t"), ("LR", 34, "n"), ("Pkgs", 44, "n"), ("Kahan gaya", 170, "t"), ("Aakhri LR", 56, "d"), ("Total Rs", 74, "r"), ("Mila Rs", 74, "r"), ("Baaki Rs", 74, "r")], "rows": T})],
            (("Truck", str(len([k for k in g if k]))), ("LR", str(len(rows))), ("Total", round(sum(map(_rk_tot, rows)), 2))), "rkt")

def _rk_pk_sum(v):
    return round(sum(map(_rk_pk, v)), 2)

# ---------- Reports page ----------
def rep_center():
    R = {"📄 LR Report (day / month / LR list)": reports_page, "🧾 Invoice Report": rk_invoice, "🚛 Truck-wise Report": rk_truck, "📗 Consignor / Consignee Ledger": rk_ledger, "👥 Party-wise baaki": rk_due}
    w = st.selectbox("📑 Kaunsi report chahiye?", list(R), key="rk_which") if len(R) > 1 else list(R)[0]
    R[w]()

MENU = ["Naya LR", "Saved LR", "🧾 Bill", "🗂️ Saved Bills", "🏢 Parties", "📒 LR Register", "📊 Reports", "Company Details", "💾 Backup", "🔐 Password"]
if st.session_state.get("_open_bill_next"):
    open_bill_cb(st.session_state.pop("_open_bill_next"))
page = st.radio("Menu", MENU, horizontal=True, key="page", label_visibility="collapsed")
if page not in ("Naya LR", "🧾 Bill", "Company Details", "💾 Backup", "🔐 Password", "🚚 Challan", "Subscription"):   # list wale page chaude, taaki Edit / Delete dikhe
    st.markdown("<style>[data-testid='stMainBlockContainer'], .block-container {max-width: 1500px !important;}</style>", unsafe_allow_html=True)
if page != "📒 LR Register":
    st.session_state["rg_edit"] = None      # adhura badlav agli nayi entry par na lage
_del_msg()   # kisi bhi page par delete ka jawab

if page == "💾 Backup":
    backup_page()

if page == "🔐 Password":
    st.subheader("Password badlein")
    with st.form("pw_change", clear_on_submit=True):
        old = st.text_input("Purana password", type="password")
        n1 = st.text_input("Naya password", type="password")
        n2 = st.text_input("Naya password dobara", type="password")
        if st.form_submit_button("💾 Password badlein", type="primary", use_container_width=True):
            try:
                if not pw_check(old, pw_get()):
                    st.error("Purana password galat hai.")
                elif len(n1) < 4:
                    st.error("Naya password kam se kam 4 akshar ka rakhein.")
                elif n1 != n2:
                    st.error("Naye dono password ek jaise nahi hain.")
                else:
                    pw_set(n1)
                    st.success("Password badal gaya. Agli baar naya password daalein.")
            except Exception as e:
                st.error(f"Password nahi badla: {e}")
    st.caption("Password bhool jaayein to Streamlit Secrets mein MASTER_PASSWORD = \"koi password\" daalkar usse khol sakte hain, phir yahan naya password rakh dein.")
    st.divider()
    if st.button("🚪 Logout", use_container_width=True):
        st.session_state["auth"] = False
        st.rerun()

if page == "🧾 Bill":
    bill_page()

if page == "🗂️ Saved Bills":
    saved_bills_page()

if page == "🏢 Parties":
    parties_page()

if page == "📒 LR Register":
    register_page()

if page == "📊 Reports":
    rep_center()


if page == "Naya LR":
    if st.session_state.get("edit_lr"):
        st.info(f"✏️ Edit mode: LR {st.session_state['edit_lr']} - badlav karke PDF download karein, LR apne aap update ho jaayega.")
    _g = st.session_state.get("audio_gen", 0)
    st.audio_input("🎤 Mic dabake bolein, phir rok dein", key=f"mic_{_g}")
    st.file_uploader("📁 Ya voice file upload karein (WhatsApp voice note, mp3, m4a, wav, ogg, opus)",
                     type=["wav", "mp3", "m4a", "aac", "ogg", "opus", "oga", "flac"], key=f"upl_{_g}")
    st.text_area("Ya yahan type karein / bola hua text edit karein", key="spoken", height=80)
    st.button("🤖 Form bharein", type="primary", use_container_width=True, on_click=do_fill)
    if "msg" in st.session_state:
        kind, txt = st.session_state.pop("msg")
        getattr(st, kind)(txt)

    st.subheader("LR Form")
    plist = parties()
    c1, c2 = st.columns(2)
    c1.text_input("LR No.", key="f_lr_no")
    c2.date_input("Date", key="f_date")
    _no = _norm_no(st.session_state["f_lr_no"])
    if _no and _no in lr_numbers() and _norm_no(st.session_state.get("edit_lr")) != _no:
        st.warning(f"⚠️ LR {st.session_state['f_lr_no'].strip()} pehle se ban chuki hai! Naya LR number daalein, "
                   "ya purani LR badalni ho to 'Saved LR' se Edit karein.")
    st.session_state["_pb_full"] = True
    _party_block()
    st.session_state["_pb_full"] = False
    c1, c2 = st.columns(2)
    c1.text_input("Truck No.", key="f_truck")
    c2.text_input("Truck Type", key="f_truck_type", placeholder="jaise 16 MT TRUCK")
    c1.text_input("Driver Name", key="f_driver")
    c2.text_input("Driver Mobile", key="f_driver_mob")
    st.markdown("**Items** (Packages · Packing · Description · poora Weight pehli line mein)")
    for i in range(int(st.session_state["n_items"])):
        if i:
            st.markdown(f"<div style='margin-top:4px;font-size:0.85em;opacity:.7'>Item {i + 1}</div>", unsafe_allow_html=True)
        if i == 0:
            a, b, w1 = st.columns([1, 1.6, 1.6])
        else:   # doosre item mein weight nahi - khaali jagah na bane
            a, b = st.columns([1, 1.6])
        a.text_input("Packages", key=f"f_ipk_{i}", placeholder="Nag (na ho to khaali)")
        b.text_input("Method of Packing", key=f"f_ipack_{i}", placeholder="Packing")
        # Description: poori chaudai, 2 line ooncha - lamba description poora dikhe
        st.text_area("Description", key=f"f_idesc_{i}", height=72, placeholder="Description (lamba ho to bhi yahan poora likhein)")
        if i == 0:   # Weight sirf pehle item ke saath; 2nd, 3rd item mein khaali
            w1.text_input("Weight", key="f_weight", placeholder="2 MT / 500 KG / Fixed", on_change=_lr_rate_cb,
                          help="Unit saath mein likhein: 2 MT, 500 KG ya Fixed. Sirf number likha to KG maana jaayega.")
    i1, i2 = st.columns(2)
    i1.button("➕ Item jodein", use_container_width=True, on_click=add_item, disabled=st.session_state["n_items"] >= MAXI)
    i2.button("➖ Aakhri item hatayein", use_container_width=True, on_click=del_item, disabled=st.session_state["n_items"] <= 1)
    r1, r2, r3 = st.columns(3)
    r1.text_input("Rate Rs.", key="f_rate", on_change=_lr_rate_cb, placeholder="jaise 850",
                  help="Rate daalte hi Freight apne aap ban jaata hai (Weight x Rate). Freight haath se bhi badal sakte hain. Ye rate bill mein bhi jaata hai.")
    r2.selectbox("Rate kis par", list(RATE_UNITS), key="f_runit", format_func=RATE_UNITS.get, on_change=_lr_rate_cb)
    if num(st.session_state.get("f_rate")):
        r3.caption(f"Freight = {st.session_state.get('f_weight') or '?'} x Rs {st.session_state['f_rate']} {RATE_UNITS[st.session_state['f_runit']].lower()}")
    c1, c2, c3 = st.columns(3)
    c1.selectbox("Payment Mode", ["TBB", "To Pay", "Paid"], key="f_ftype", on_change=_ftype_cb)
    c2.text_input("Freight Rs.", key="f_freight"); c3.text_input("Advance Rs.", key="f_advance")
    st.text_area("Other Charges (har line mein ek: naam aur rakam)", key="f_ocharge", height=72, placeholder="HAMALI 500\nDETENTION 1000")
    st.checkbox("LR par Freight / Advance / Balance bhi chhapein (Other Charges ke khane mein)", key="f_show_frt",
                help="Aapki LR copy mein freight nahi chhapta, isliye TBB / Paid par band rehta hai. To Pay chunte hi apne aap chalu hota hai.")
    c1, c2 = st.columns(2)
    c1.text_input("Party Invoice / Challan No. (ek se zyada ho to comma se)", key="f_invoice")
    c2.text_input("Invoice Amount (maal ki keemat)", key="f_value")
    c1.text_input("E-way Bill No.", key="f_ewaybill", placeholder="na ho to khaali")
    c2.text_input("PO Number", key="f_po", placeholder="na ho to khaali")
    _t = lr_totals({k: st.session_state["f_" + k] for k in KEYS})
    st.write(f"**Total: Rs {inr(_t['gross'])}  |  Advance: Rs {inr(_t['adv'])}  |  Balance: Rs {inr(_t['topay'])}**")

    st.checkbox("✍️ Digital signature lagayein", key="f_sign")
    d = {k: st.session_state["f_" + k] for k in KEYS}
    d["items"] = get_items(st.session_state)
    d["packages"], d["packing"], d["descr"] = items_summary(d["items"])
    d["sign"] = st.session_state["f_sign"]
    d["weight"], d["wunit"] = parse_wt(st.session_state["f_weight"])
    d["ftype"] = st.session_state["f_ftype"]; d["date"] = str(st.session_state["f_date"])
    d["consignor_gst"] = str(st.session_state["f_cnor_gst"]).strip().upper()
    d["consignee_gst"] = str(st.session_state["f_cnee_gst"]).strip().upper()
    d["po_no"] = str(st.session_state.get("f_po", "")).strip()
    d["show_frt"] = bool(st.session_state.get("f_show_frt"))
    d["runit"] = st.session_state.get("f_runit", "MT")
    copy_choice("ncopy_new")
    b1, b2, b3 = st.columns(3)
    editing = st.session_state.get("edit_lr")
    sv = "💾 Update" if editing else "💾 Save"
    pdf = make_pdf(d)
    fname = pdf_name(d)
    wa_to = cfg("WA_TO", "")
    if wa_ready() and wa_number(wa_to):
        st.checkbox(f"📲 PDF download karte hi WhatsApp par {wa_number(wa_to)} ko bhejein", value=True, key="f_wa")
    send = wa_ready() and wa_number(wa_to) and st.session_state.get("f_wa", True)
    _prob = lr_save_problem(d)
    if _prob:
        st.warning("⚠️ " + _prob + "  (Save hone ke baad hi PDF / Print milega.)")
    if send:
        summary = f"{d['lr_no']} | {d['frm']} se {d['to']} | {d['consignor']}"[:200]
        caption = f"LR No: {d['lr_no']}\n{d['frm']} to {d['to']}\nConsignor: {d['consignor']}\nConsignee: {d['consignee']}\nTruck: {d['truck']}\nGoods: {d['packages']} {d['packing']} {d['descr']}"
        b1.button(f"{sv} + 📄 PDF + WhatsApp", use_container_width=True, type="primary", disabled=bool(_prob), key='dfr2977', on_click=_defer_cb, args=('dfr2977',))
        _run_defer('dfr2977', dl_cb, (d, pdf, fname, wa_to, caption, summary), dl=(pdf, fname))
    else:
        b1.button(f"{sv} + 📄 PDF", use_container_width=True, type="primary", disabled=bool(_prob), key='dfr2980', on_click=_defer_cb, args=('dfr2980',))
        _run_defer('dfr2980', dl_cb, (d,), dl=(pdf, fname))
        if not wa_ready():
            st.caption("WhatsApp par apne aap bhejne ke liye secrets mein WA_TOKEN aur WA_PHONE_ID daalein.")
    try:
        b3.download_button("🔳 QR (PNG)", qr_png(lr_qr_payload(d)), file_name=f"{d['lr_no']}_QR.png", mime="image/png", use_container_width=True)
    except Exception as e:
        b3.caption(f"QR nahi bana: {e}")
    b2.button(f"{sv} + 🖨️ Print", use_container_width=True, disabled=bool(_prob), key='dfr2988', on_click=_defer_cb, args=('dfr2988',))
    _run_defer('dfr2988', save_print_cb, (d,))
    if st.session_state.pop("do_print_lr", False):
        st.caption("LR save ho gaya. Print window na khule (mobile par) to ye button dabayein:")
        print_button(pdf, "🖨️ LR Print karein", "plr", auto=True)
    if "msg2" in st.session_state:
        kind, txt = st.session_state.pop("msg2")
        getattr(st, kind)(txt)
    st.button("🧾 Is LR ka Bill banayein", use_container_width=True, key='dfr2995', on_click=_defer_cb, args=('dfr2995',))
    _run_defer('dfr2995', bill_from_form_cb, (d,))
    st.button("➕ Naya LR (form saaf)", use_container_width=True, on_click=reset_form)


def _lr_table(df, acts):
    """List: line par click karke LR chunein; aakhri mein Edit / Delete."""
    st.caption("👇 List mein kisi bhi LR ki line par click karein, neeche uske Edit / Bill / Print button aa jayenge.")
    return sel_table(df, acts, "lr_table")


def _lr_pick_ui(shown, sel):
    """List click ya LR number se ek LR chunein; kuch na chuna ho to None."""
    _click_wins(sel, "lr_jump", "_lr_last")
    j1, _j2 = st.columns([3, 1])
    jn = j1.text_input("Ya LR number likhein", key="lr_jump", placeholder="LR number").strip().upper()
    if jn:
        hit = [i for i, r in enumerate(shown) if str(r.get("lr_no", "")).strip().upper() == jn]
        if hit:
            pick = hit[0]
        else:
            j1.caption("Ye LR number list mein nahi mila.")
            return None
    elif sel and sel[0] < len(shown):
        pick = sel[0]
    else:
        st.info("Upar list mein LR par click karein (ya LR number likhein).")
        return None
    r_ = shown[pick]
    st.markdown(f"**Chuna gaya LR: {r_.get('lr_no', '')}** | {r_.get('date', '')} | {r_.get('consignor', '')} ➜ {r_.get('consignee', '')}")
    return pick


if page == "Saved LR":
    st.caption("Storage: " + storage_mode())
    try:
        rows = lr_all()
    except Exception as e:
        rows = []
        st.error(f"Saved LR nahi mil paye: {e}")
    if not rows:
        st.info("Abhi koi LR save nahi hua. PDF download karte hi LR apne aap save ho jaata hai.")
    else:
        q = st.text_input("🔎 Khojein (LR number, party, truck, city...)", key="lr_q").strip().lower()
        def _line(r):
            return " ".join(str(r.get(k, "")) for k in ("lr_no", "consignor", "consignee", "frm", "to", "truck", "invoice")).lower()
        shown = [r for r in rows if q in _line(r)] if q else rows
        def _dd(x):
            try:
                return dt.date.fromisoformat(str(x)).strftime("%d-%m-%Y")
            except ValueError:
                return str(x)
        df = pd.DataFrame([{"LR No": r["lr_no"], "Date": _dd(r["date"]), "Consignor": r["consignor"], "Consignee": r["consignee"],
                            "From": r["frm"], "To": r["to"], "Truck": r["truck"], "Weight": wtxt(r), "Freight": r["freight"],
                            "Advance": r["advance"], "Invoice": r["invoice"],
                            "Bill No": (r.get("bill") or r.get("billed_in") or {}).get("inv_no", "")} for r in shown])
        _sel_rows = _lr_table(df, [A_lr(r) for r in shown])
        if shown:
            idx = _lr_pick_ui(shown, _sel_rows)
            if idx is not None:
                e1, e2 = st.columns(2)
                e1.button("✏️ Ye LR edit karein / PDF dobara banayein", type="primary", use_container_width=True,
                          on_click=edit_lr_cb, args=(shown[idx],))
                e2.button("🧾 Bill dekhein" if (shown[idx].get("bill") or shown[idx].get("billed_in")) else "🧾 Is LR ka Bill banayein", use_container_width=True,
                          on_click=open_bill_cb, args=(shown[idx]["lr_no"],))
                delete_ui("lr", shown[idx]["lr_no"], f"LR {shown[idx]['lr_no']}")
                copy_choice("ncopy_saved")
                p1, p2 = st.columns(2)
                with p1:
                    try:
                        print_button(make_pdf(shown[idx]), f"🖨️ LR {shown[idx]['lr_no']} Print", "slr")
                    except Exception as e:
                        st.caption(f"LR print nahi bana: {e}")
                with p2:
                    if shown[idx].get("bill"):
                        try:
                            print_button(make_bill_pdf(shown[idx], shown[idx]["bill"]), f"🖨️ Bill {shown[idx]['bill'].get('inv_no', '')} Print", "sbill")
                        except Exception as e:
                            st.caption(f"Bill print nahi bana: {e}")
        else:
            st.warning("Koi LR nahi mila.")
        st.download_button("⬇️ Excel/CSV", df.to_csv(index=False).encode("utf-8-sig"), "lr_list.csv", "text/csv")

if page == "Company Details":
    st.caption("Ye details LR ke PDF mein upar chhapti hain. Badalkar Save karein.")
    FIELDS = [("COMPANY_NAME", "Company ka naam", ""), 
              ("COMPANY_ADDRESS", "Poora address", ""), ("GSTIN", "GSTIN", ""),
              ("MOBILES", "Mobile numbers (comma se alag, max 3)", ""), ("EMAIL", "Email", ""),
              ("TRANSPORTER_ID", "Transporter ID (khaali = nahi chhapega)", ""), ("TERMS", "Terms & Conditions (har line ek shart)", ""),
              ("LR_COPIES", "LR ki copies (comma se alag; har copy ka alag page)", "CONSIGNEE COPY,CONSIGNOR COPY,DRIVER COPY,TRANSPORTER COPY"),
              ("APP_URL", "App ka online link (QR scan par LR isi se khulega, jaise https://xxxx.streamlit.app)", ""), ("LR_PREFIX", "LR number ka prefix (jaise YL-, khaali = sirf number)", ""), ("LR_START", "Pehla LR number (is software se)", "11292"),
              ("WA_TO", "WhatsApp number jis par LR PDF jaana hai (country code ke saath, jaise 919876543210)", ""),
              ("BILL_PREFIX", "Bill number ka prefix (jaise YL/26-27/)", ""),
              ("BILL_START", "Pehla bill number (is software se banne wala, jaise 286)", "1"),
              ("BILL_COPIES", "Bill ki copies (comma se alag, jaise ORIGINAL FOR RECIPIENT,DUPLICATE FOR TRANSPORTER)", "ORIGINAL FOR RECIPIENT"),
              ] + BANK_FIELDS
    with st.form("company"):
        vals = {k: (st.text_area(lab, value=cfg(k, dflt), key="cfg_" + k, height=140 if k == "TERMS" else 72) if k in ("TERMS", "COMPANY_ADDRESS")
                    else st.text_input(lab, value=cfg(k, dflt), key="cfg_" + k)) for k, lab, dflt in FIELDS}
        logo = st.file_uploader("Logo (png/jpg) - LR ke upar-baayen kone mein lagega", type=["png", "jpg", "jpeg"])
        stamp_up = st.file_uploader("Rubber stamp (png/jpg) - bill par sign ke saath lagega", type=["png", "jpg", "jpeg"])
        sign_up = st.file_uploader("Digital signature (png/jpg) - LR par neeche beech mein aur Invoice par lagega", type=["png", "jpg", "jpeg"])
        if st.form_submit_button("💾 Save Company Details", use_container_width=True):
            try:
                cfg_save(vals)
                if logo is not None:
                    img_save("logo", prep_png(logo.getvalue(), max_w=900))
                if stamp_up is not None:
                    img_save("stamp", prep_png(stamp_up.getvalue(), ink=(88, 60, 185), max_w=900))
                if sign_up is not None:
                    img_save("sign", prep_png(sign_up.getvalue(), ink=(20, 50, 200), max_w=700))
            except Exception as e:
                st.error(f"Poora save nahi hua: {e}")
            else:
                st.success("Save ho gaya. Ab se PDF mein ye details aayengi.")
    cc1, cc2 = st.columns(2)
    if os.path.exists(LOGO):
        cc1.image(LOGO, width=90, caption="Current logo")
    if os.path.exists(SIGN):
        cc2.image(SIGN, width=140, caption="Current signature")
    if os.path.exists(STAMP):
        st.image(STAMP, width=200, caption="Current rubber stamp")

st.session_state.pop("_defer", None)   # na chala ho to agli baar mat chalao
