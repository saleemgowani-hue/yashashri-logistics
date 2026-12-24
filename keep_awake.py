"""Yashashri Logistic - Voice LR ko jagaye rakhta hai.
GitHub Actions har 4 ghante ise chalata hai (.github/workflows/keep_awake.yml).
1. Asli browser (Playwright) se app kholta hai. App so rahi ho to "Yes, get this app back up!" dabata hai.
2. Supabase ko bhi ek chhota request bhejta hai, taaki free project pause na ho.
APP_URL neeche badlein, ya GitHub > Settings > Secrets and variables > Actions mein APP_URL daalein.
"""
import os, sys, time, urllib.request

APP_URL = os.environ.get("APP_URL") or "https://yashashri-logistics.streamlit.app/"
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")
SUPABASE_TABLE = os.environ.get("SUPABASE_TABLE", "lr_yashashri")


def wake_app():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        print("Khol rahe hain:", APP_URL)
        pg.goto(APP_URL, wait_until="domcontentloaded", timeout=120000)
        time.sleep(8)
        btn = pg.get_by_role("button", name="Yes, get this app back up!")
        if btn.count():
            print("App so rahi thi - jaga rahe hain...")
            btn.first.click()
            time.sleep(90)   # app ko boot hone ka samay
        else:
            print("App pehle se jaag rahi hai.")
        time.sleep(20)       # thodi der khuli rakho taaki session gine
        b.close()


def ping_supabase():
    if not (SUPABASE_URL and SUPABASE_KEY):
        print("Supabase secrets nahi diye - Supabase ping chhod rahe hain.")
        return
    req = urllib.request.Request(f"{SUPABASE_URL}/rest/v1/{SUPABASE_TABLE}?select=lr_no&limit=1",
                                 headers={"apikey": SUPABASE_KEY})
    if not SUPABASE_KEY.startswith("sb_"):
        req.add_header("Authorization", "Bearer " + SUPABASE_KEY)
    with urllib.request.urlopen(req, timeout=30) as r:
        print("Supabase ping:", r.status)


if __name__ == "__main__":
    ok = True
    for step in (wake_app, ping_supabase):
        try:
            step()
        except Exception as e:
            ok = False
            print(f"{step.__name__} mein error: {e}")
    sys.exit(0 if ok else 1)
