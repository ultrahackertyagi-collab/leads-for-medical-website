#!/usr/bin/env python3
"""
WhatsApp bulk sender for the "Uttar Pradesh Medical Leads" sheet.

Ek-ek karke manually message karne ki zarurat nahi: ye script WhatsApp Web
ko browser me khol kar har number par ek message bhejti hai, apne-aap.

SETUP (ek baar)
---------------
1. Python 3.9+ install ho.
2. pip install playwright
3. python -m playwright install chromium
4. Google Sheet kholo -> File > Download > Comma-separated values (.csv)
   File ka naam leads.csv rakho (is script ke folder me).

RUN
---
  # pehle test (kuch nahi bhejega, sirf dikhayega kya jaayega):
  python whatsapp_bulk_sender.py --dry-run

  # asli sending (pehli baar browser khulega, QR code scan karo):
  python whatsapp_bulk_sender.py --limit 40

Important
---------
- Har run me default 40 messages tak hi jaayenge (--limit se badal sakte ho).
  Zyada bulk messages se WhatsApp number block/ban ho sakta hai.
- Delay random (default 45-90 sec) rakha hai. Ise kam mat karna.
- Jo number pehle bhej diya gaya hai, wo sent_log.csv se skip ho jaata hai,
  to script dobara chalane par duplicate message nahi jaayega.
- WhatsApp ki policy: sirf un logon ko message karein jinhe aap jaante hain
  ya jinhone aapse contact allow kiya ho. Cold spam se account ban ho sakta hai.
- Message text neeche MESSAGE_TEMPLATE me hai, apni details daal kar edit karo.
"""

import argparse
import csv
import os
import random
import sys
import time
from datetime import datetime
from urllib.parse import quote

# ----------------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------------

DEFAULT_CSV = "leads.csv"
SENT_LOG = "sent_log.csv"
SESSION_DIR = "whatsapp_session"  # login session yahin save hoga (QR sirf ek baar)
COUNTRY_CODE = "91"               # India. Sheet me number bina +91 ke hi hai.

# {name} ki jagah lead ka hospital/clinic ka naam aayega.
MESSAGE_TEMPLATE = (
    "Namaste {name} team,\n\n"
    "Main Kartik Tyagi, KP Tyagi Tech Solutions se bol raha hoon.\n\n"
    "UP FSDA ke order (FSDA/OC/2026-27/3208) ke mutabik pharmacies ko apni website par "
    "licence, pharmacist, weekly stock aur counter par website/QR code dikhana zaroori hai. "
    "Hospital pharmacy ke liye medicine price list bhi.\n\n"
    "Hum ye website sirf Rs. 1500 me bana dete hain, aapke documents ke hisaab se, "
    "aur weekly stock update ka simple setup bhi kar dete hain.\n\n"
    "Sample kaam dekhiye: biktana.in\n"
    "Meri website: kptyagi.store\n\n"
    "Call/WhatsApp: +918218259756\n\n"
    "Kya main 2 minute me aapko samjha sakta hoon? Interest nahi hai to bata dijiye, "
    "dobara message nahi karenge.\n\n"
    "Dhanyavaad."
)

MIN_DELAY = 45   # seconds
MAX_DELAY = 90   # seconds
DEFAULT_LIMIT = 40


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------

def clean_phone(raw: str) -> str:
    """Sheet ka number (e.g. 9058359428) -> digits only, 10 digit."""
    digits = "".join(ch for ch in str(raw) if ch.isdigit())
    if digits.startswith(COUNTRY_CODE) and len(digits) == 12:
        digits = digits[2:]
    return digits


def load_leads(csv_path: str):
    """CSV read karta hai. Columns: name, phone, ... (Sheet ke header jaise hi)."""
    leads = []
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if not header:
            sys.exit(f"ERROR: {csv_path} khaali hai.")
        for row in reader:
            if len(row) < 2:
                continue
            name = row[0].strip()
            phone = clean_phone(row[1])
            city = row[5].strip() if len(row) > 5 else ""
            if name and len(phone) == 10:
                leads.append({"name": name, "phone": phone, "city": city})
    # same number ek hi baar
    seen, unique = set(), []
    for lead in leads:
        if lead["phone"] not in seen:
            seen.add(lead["phone"])
            unique.append(lead)
    return unique


def load_sent_numbers():
    if not os.path.exists(SENT_LOG):
        return set()
    with open(SENT_LOG, newline="", encoding="utf-8") as f:
        return {r["phone"] for r in csv.DictReader(f) if r.get("status") == "sent"}


def log_result(lead, status, note=""):
    new_file = not os.path.exists(SENT_LOG)
    with open(SENT_LOG, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(["time", "name", "phone", "city", "status", "note"])
        w.writerow([datetime.now().isoformat(timespec="seconds"),
                    lead["name"], lead["phone"], lead["city"], status, note])


def build_message(lead) -> str:
    return MESSAGE_TEMPLATE.format(name=lead["name"])


# ----------------------------------------------------------------------------
# WhatsApp Web sending
# ----------------------------------------------------------------------------

def send_one(page, lead) -> tuple[str, str]:
    """Ek lead ko message bhejta hai. Returns (status, note)."""
    url = (f"https://web.whatsapp.com/send?phone={COUNTRY_CODE}{lead['phone']}"
           f"&text={quote(build_message(lead))}")
    page.goto(url, wait_until="domcontentloaded")

    # Ya to chat box aayega, ya "invalid phone number" popup.
    send_btn = page.locator('span[data-icon="send"], button[aria-label="Send"]').first
    try:
        send_btn.wait_for(state="visible", timeout=45_000)
    except Exception:
        invalid = page.get_by_text("invalid", exact=False).count()
        return ("failed", "number WhatsApp par nahi hai" if invalid else "send button nahi mila")

    time.sleep(2)
    send_btn.click()
    # Message tick ho jaane ka wait
    time.sleep(3)
    return ("sent", "")


def wait_for_login(page, timeout=240):
    """Chat list (#side) visible hone ka wait karta hai = login complete."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        side = page.locator("#side")
        try:
            if side.count() > 0 and side.first.is_visible():
                return True
        except Exception:
            pass
        time.sleep(2)
    return False


def run(args):
    leads = load_leads(args.csv)
    sent = load_sent_numbers()
    todo = [l for l in leads if l["phone"] not in sent]

    print(f"Total unique leads: {len(leads)} | already sent: {len(leads) - len(todo)} | "
          f"pending: {len(todo)}")

    batch = todo[: args.limit]
    print(f"Is run me: {len(batch)} messages (limit {args.limit}).\n")

    if args.dry_run:
        for i, lead in enumerate(batch, 1):
            print(f"[{i}] {lead['name']} ({lead['city']}) -> +{COUNTRY_CODE}{lead['phone']}")
        print("\n--- Message preview ---")
        if batch:
            print(build_message(batch[0]))
        print("\nDry run: kuch bheja nahi gaya.")
        return

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            SESSION_DIR, headless=False, viewport={"width": 1280, "height": 900}
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://web.whatsapp.com", wait_until="domcontentloaded")
        print("WhatsApp Web khul gaya. Agar QR dikhe to phone se scan karo.")
        if not wait_for_login(page):
            ctx.close()
            sys.exit("ERROR: WhatsApp Web login nahi hua (4 min). Browser me QR dekhiye.")
        print("Login ho gaya. Messages bhejna shuru.")
        time.sleep(3)

        try:
            for i, lead in enumerate(batch, 1):
                try:
                    status, note = send_one(page, lead)
                except Exception as e:  # network/UI glitch
                    status, note = "error", str(e)[:150]
                log_result(lead, status, note)
                print(f"[{i}/{len(batch)}] {status:7} {lead['name']} ({lead['city']}) {note}")

                if i < len(batch):
                    wait = random.randint(MIN_DELAY, MAX_DELAY)
                    print(f"    ... {wait} sec wait")
                    time.sleep(wait)
        except KeyboardInterrupt:
            print("\nRok diya gaya. Jo bheja gaya hai wo sent_log.csv me hai.")
        finally:
            ctx.close()

    print("\nDone. Results: sent_log.csv")


def main():
    parser = argparse.ArgumentParser(description="Bulk WhatsApp sender for leads CSV")
    parser.add_argument("--csv", default=DEFAULT_CSV, help="Sheet ki CSV file (default: leads.csv)")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT,
                        help=f"Ek run me max messages (default {DEFAULT_LIMIT})")
    parser.add_argument("--dry-run", action="store_true", help="Sirf list dikhao, kuch mat bhejo")
    args = parser.parse_args()

    if not os.path.exists(args.csv):
        sys.exit(f"ERROR: '{args.csv}' nahi mili. Sheet ko CSV me download karke isi folder me rakho.")
    run(args)


if __name__ == "__main__":
    main()
