YASHASHRI LOGISTIC - VOICE LR          SSG Softech Solution

LAPTOP PAR CHALANA (Windows)
1. Python 3.11 ya 3.12 install karein (python.org) - "Add Python to PATH" zaroor tick karein.
2. ZIP extract karein, run.bat par double-click karein. Pehli baar internet chahiye (libraries, 2-5 minute).
3. Notepad khule to GEMINI_API_KEY daalkar save karein. Browser mein http://localhost:8501 khulega.
4. Pehli baar app khud naya password banwayega.
Data lr.db file mein rehta hai - backup ke liye isi file ki copy rakhein. Update karte waqt lr.db aur secrets.toml na hataayein.
Voice ke liye internet chahiye; LR, Invoice, print, register, reports bina internet ke chalte hain.

ONLINE CHALANA (GitHub + Streamlit Cloud + Supabase)
1. Supabase > "Voice To LR" project > SQL Editor mein supabase_table.sql chalayein (table: lr_yashashri).
2. GitHub par nayi repo banakar is folder ki files daalein. secrets.toml aur lr.db GitHub par KABHI na daalein.
3. share.streamlit.io par app banayein (main file: app.py), Settings > Secrets mein secrets_online_sample.txt wali cheezein bharein.
4. App ka link keep_awake.py mein APP_URL par daalein (abhi andaaze se yashashri-logistics.streamlit.app hai).
   Repo > Settings > Secrets > Actions mein SUPABASE_URL aur SUPABASE_KEY bhi daalein.

LR
- Jaise bolein: "Tirupur se Jaysingpur, truck MH09CA9713, 16 MT truck, driver Desai, consignor Ganesh Packaging,
  consignee Ghodawat Consumer Limited, food item, 1000 kg, invoice number 30215, TBB"
- Consignor / Consignee ka address aur GSTIN ek baar daalein, agli baar naam chunte hi apne aap aayega.
- Other Charges: har line mein ek, jaise  HAMALI 500
- Freight LR par nahi chhapta (aapki copy jaisa). To Pay chunne par Freight / Advance / Balance apne aap chhapta hai; tick se band-chalu karein.
- Agla LR number 11292 se shuru hai. Company Details mein "Pehla LR number" se badlein.

INVOICE
- Ek LR ya kai LR ka ek bill. GST (RCM 5%) ya Non GST. Bill number YL/26-27/1 se shuru; Company Details mein badlein.
- Naye financial year mein Bill prefix badal dein.

SIGNATURE / STAMP
- Company Details mein upload karein. Signature LR par neeche beech mein aur Invoice par, stamp Invoice par lagega.
