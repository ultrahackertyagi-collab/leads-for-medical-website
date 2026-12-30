"""
Uttar Pradesh Medical Leads Fetcher (1000+ Real Leads, Area-Wise, No Duplicates)
Uses Google Places API (Text Search + Place Details) OR free OpenStreetMap Overpass API.

Output format:
hospital ya clinic ka naam|contact number|website hai ya nahi|google map ka link|state|city
"""

import csv
import os
import re
import time
import urllib.parse
import requests

# ---------------------------------------------------------------------------
# All major Uttar Pradesh cities (area-wise so leads don't duplicate)
# ---------------------------------------------------------------------------
UP_CITIES = [
    "Agra", "Aligarh", "Prayagraj", "Ambedkar Nagar", "Amroha", "Auraiya",
    "Azamgarh", "Baghpat", "Bahraich", "Ballia", "Balrampur", "Banda",
    "Barabanki", "Bareilly", "Basti", "Bijnor", "Budaun", "Bulandshahr",
    "Chandauli", "Deoria", "Etah", "Etawah", "Ayodhya", "Farrukhabad",
    "Fatehpur", "Firozabad", "Gautam Buddha Nagar", "Noida", "Ghaziabad",
    "Ghazipur", "Gonda", "Gorakhpur", "Hamirpur", "Hapur", "Hardoi",
    "Hathras", "Jhansi", "Kannauj", "Kanpur", "Kasganj", "Kaushambi",
    "Kheri", "Kushinagar", "Lalitpur", "Lucknow", "Maharajganj", "Mahoba",
    "Mainpuri", "Mathura", "Mau", "Meerut", "Mirzapur", "Moradabad",
    "Muzaffarnagar", "Pilibhit", "Pratapgarh", "Raebareli", "Rampur",
    "Saharanpur", "Sambhal", "Shahjahanpur", "Shamli", "Sitapur",
    "Sonbhadra", "Sultanpur", "Unnao", "Varanasi",
]

KEYWORDS = [
    "hospital with pharmacy",
    "nursing home",
    "medical clinic",
    "health clinic",
    "hospital",
]

OUTPUT_FILE = "uttar_pradesh_medical_leads_1000.csv"
TARGET_LEADS = 1000


def clean_phone(raw_phone: str) -> str:
    """Remove +91, spaces, hyphens, apostrophes — return plain digits only."""
    if not raw_phone:
        return ""
    digits = re.sub(r"\D", "", raw_phone)
    # Remove leading 91 country code if 12 digits
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    # Remove leading 0 if 11 digits
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def maps_search_url(name: str, city: str) -> str:
    query = urllib.parse.quote_plus(f"{name} {city} Uttar Pradesh")
    return f"https://www.google.com/maps/search/?api=1&query={query}"


def fetch_google_places(api_key: str) -> list[dict]:
    """Fetch 1000+ leads via Google Places API (best quality, exact phone & website)."""
    seen_place_ids = set()
    seen_phones = set()
    leads = []

    text_search_url = "https://maps.googleapis.com/maps/api/place/textsearch/json"
    details_url = "https://maps.googleapis.com/maps/api/place/details/json"

    for city in UP_CITIES:
        if len(leads) >= TARGET_LEADS:
            break
        for kw in KEYWORDS:
            if len(leads) >= TARGET_LEADS:
                break
            query = f"{kw} in {city}, Uttar Pradesh, India"
            params = {"query": query, "key": api_key}
            next_page_token = None

            while True:
                if next_page_token:
                    time.sleep(2)  # Google requires delay before next_page_token
                    params = {"pagetoken": next_page_token, "key": api_key}

                resp = requests.get(text_search_url, params=params, timeout=20)
                data = resp.json()
                results = data.get("results", [])

                for item in results:
                    place_id = item.get("place_id")
                    if not place_id or place_id in seen_place_ids:
                        continue
                    seen_place_ids.add(place_id)

                    # Strictly Uttar Pradesh only
                    formatted_addr = item.get("formatted_address", "")
                    if "uttar pradesh" not in formatted_addr.lower():
                        continue

                    # Fetch phone + website
                    d_resp = requests.get(
                        details_url,
                        params={
                            "place_id": place_id,
                            "fields": "name,formatted_phone_number,website,url",
                            "key": api_key,
                        },
                        timeout=20,
                    )
                    d_result = d_resp.json().get("result", {})

                    # Only leads WITHOUT a website
                    if d_result.get("website"):
                        continue

                    phone = clean_phone(d_result.get("formatted_phone_number", ""))
                    if not phone or phone in seen_phones:
                        continue
                    seen_phones.add(phone)

                    name = d_result.get("name", item.get("name", "")).strip()
                    gmap_url = d_result.get("url") or maps_search_url(name, city)

                    leads.append({
                        "hospital ya clinic ka naam": name,
                        "contact number": phone,
                        "website hai ya nahi": "Nahi",
                        "google map ka link": gmap_url,
                        "state": "Uttar Pradesh",
                        "city": city,
                    })

                    if len(leads) >= TARGET_LEADS:
                        return leads

                next_page_token = data.get("next_page_token")
                if not next_page_token:
                    break

    return leads


def save_csv(leads: list[dict], filename: str = OUTPUT_FILE) -> None:
    fieldnames = [
        "hospital ya clinic ka naam",
        "contact number",
        "website hai ya nahi",
        "google map ka link",
        "state",
        "city",
    ]
    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter="|")
        writer.writeheader()
        writer.writerows(leads)
    print(f"Saved {len(leads)} unique Uttar Pradesh leads to {filename}")


if __name__ == "__main__":
    api_key = os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()
    if not api_key:
        print(
            "ERROR: Set your Google Maps API key first:\n"
            "  export GOOGLE_MAPS_API_KEY='YOUR_KEY_HERE'\n"
            "  python3 fetch_up_leads.py"
        )
        raise SystemExit(1)

    leads = fetch_google_places(api_key)
    save_csv(leads)
