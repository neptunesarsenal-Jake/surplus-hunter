# hunter.py - SURPLUS HUNTER PLAYWRIGHT EDITION - ALL 12 SOURCES
# Run: python hunter.py --once --min 200 --max 2600 --query "Mauser"
# Watch: python hunter.py --watch --min 200 --max 2600
import argparse, json, os, re, time, smtplib, urllib.parse
from dataclasses import dataclass, asdict
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import requests
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"}

RARITY = {
    "FEG M44": (9, "Hungarian only 1952-53, ~180k made"),
    "Finnish M27": (8, "Pystykorva, ~77k made"),
    "Finnish M39": (6, "Best Mosin, ~102k"),
    "AG-42": (9, "Swedish Ljungman, ~30k"),
    "Argentine M1891": (7, "Loewe Berlin, antique"),
    "Chilean M1895": (6, "Loewe contract"),
    "Steyr M95": (7, "Straight-pull, 8x56R"),
    "Carcano M91/41": (5, "Long rifle rarer than carbine"),
    "K98k All Matching No Import": (9, "Bring-back"),
    "K98k": (5, "Value = matching + no import"),
    "Yugo M48": (3, "Common post-war"),
    "Mosin 91/30": (2, "17M made, most common"),
    "Mosin M44": (3, "Common Soviet"),
    "Chinese Type 53": (4, "Chinese M44 clone"),
    "Turkish M1938": (4, "K.Kale"),
    "Spanish M43": (4, "Spanish K98 copy"),
    "SKS M59": (7, "Yugo SKS, rarer than 59/66"),
    "Swiss K31": (6, "Straight-pull shooter"),
    "Enfield No.4": (4, "Common"),
    "Enfield No.1 MkIII": (5, "SMLE"),
}

@dataclass
class Listing:
    title: str
    price: float
    url: str
    source: str
    location: str = ""
    description: str = ""
    ends_in: str = ""
    rarity: float = 0.0
    value: float = 0.0
    deal: float = 0.0
    reasoning: str = ""
    first_seen: str = ""

    def __post_init__(self):
        if not self.first_seen:
            self.first_seen = datetime.now().isoformat()

def clean_price(t):
    if not t:
        return None
    t = t.replace(",", "")
    m = re.search(r"\$?\s*([\d]+\.?\d*)", t)
    try:
        return float(m.group(1)) if m else None
    except:
        return None

def parse_ends(t):
    t = t.lower()
    if "ended" in t or "closed" in t:
        return "ENDED"
    m = re.search(r"(\d+)\s*d.*?(\d+)\s*h", t)
    if m:
        return f"{m.group(1)}d {m.group(2)}h"
    m = re.search(r"(\d+)\s*h.*?(\d+)\s*m", t)
    if m:
        return f"{m.group(1)}h {m.group(2)}m"
    m = re.search(r"(\d+)\s*m", t)
    if m:
        return f"{m.group(1)}m"
    return ""

def load_config():
    cfg = {
        "min_price": 200, "max_price": 2600,
        "deal_threshold": 8.0, "rarity_threshold": 7.5,
        "check_interval_minutes": 30,
        "home_location": "Newport News",
        "nearby_cities": ["Newport News","Hampton","Yorktown","Williamsburg","Norfolk","Virginia Beach","Chesapeake","Suffolk","Portsmouth"],
        "queries": ["Mauser","Mosin","K98k","Finnish","Carcano","Enfield","Steyr","FEG"],
        "sources": ["armslist","gunbroker","poulin","rock_island","proxibid","hibid","gunboards","cmp_forum","ar15_ee","akfiles","milsurp_forum","vaguntrader"],
        "seen_file": "seen.json", "results_file": "results.json",
        "alert_email": "jakecullens2023@gmail.com",
        "smtp_user": "neptunesarsenal@gmail.com",
    }
    if os.path.exists("config.json"):
        try:
            cfg.update(json.load(open("config.json")))
        except Exception as e:
            print(f"config.json bad: {e}")
    cfg["alert_email"] = os.getenv("ALERT_EMAIL", cfg.get("alert_email", ""))
    cfg["smtp_user"] = os.getenv("SMTP_USER", cfg.get("smtp_user", ""))
    return cfg

# ============ PLAYWRIGHT HELPER ============
def pw_fetch(url, wait_ms=4000, query=""):
    # Returns (page_text, links_list) using Playwright Chromium headless
    # links_list = [(title, href, parent_text)]
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox","--disable-dev-shm-usage","--disable-gpu"])
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
                viewport={"width": 1280, "height": 900},
            )
            page = context.new_page()
            # Block images/fonts to save RAM/speed
            page.route("**/*.{png,jpg,jpeg,gif,svg,woff,woff2,ttf}", lambda route: route.abort())
            page.goto(url, timeout=30000, wait_until="domcontentloaded")
            page.wait_for_timeout(wait_ms)
            # Try to scroll to load lazy content
            try:
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                page.wait_for_timeout(1500)
            except:
                pass
            text = page.inner_text("body") if page.query_selector("body") else ""
            links = []
            try:
                anchors = page.query_selector_all("a[href]")
                for a in anchors:
                    try:
                        href = a.get_attribute("href") or ""
                        title = (a.inner_text() or "").strip()
                        if len(title) < 3 or len(title) > 150:
                            continue
                        # Get parent text for price
                        parent_text = ""
                        try:
                            parent_text = a.evaluate("el => el.parentElement ? el.parentElement.innerText.slice(0,500) : ''")
                        except:
                            parent_text = ""
                        links.append((title, href, parent_text))
                    except:
                        continue
            except:
                pass
            browser.close()
            return text, links
    except Exception as e:
        print(f"  Playwright failed for {url[:80]}: {e}")
        return "", []

def requests_fetch(url):
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        soup = BeautifulSoup(r.text, "html.parser")
        links = []
        for a in soup.select("a[href]"):
            title = a.get_text(strip=True)
            if len(title) < 3 or len(title) > 150:
                continue
            href = a.get("href", "")
            parent = a.parent.get_text() if a.parent else ""
            links.append((title, href, parent[:500]))
        return r.text, links
    except Exception as e:
        print(f"  requests failed for {url[:80]}: {e}")
        return "", []

def make_full_url(href, base):
    if not href:
        return base
    if href.startswith("http"):
        return href
    if href.startswith("//"):
        return "https:" + href
    if href.startswith("/"):
        return base.rstrip("/") + href
    return base + "/" + href

# ============ 12 SCRAPERS - ALL VIA PLAYWRIGHT ============
def scrape_armslist(q):
    out = []
    url = f"https://www.armslist.com/classifieds/search?search={urllib.parse.quote(q)}"
    _, links = pw_fetch(url, 4000)
    if not links:
        _, links = requests_fetch(url)
    for title, href, txt in links:
        if "/posts/" not in href:
            continue
        price = clean_price(txt) or clean_price(title)
        if price:
            out.append(Listing(title, price, make_full_url(href, "https://www.armslist.com"), "armslist", description=txt[:400]))
    print(f"  armslist: {len(out)} for {q}")
    return out

def scrape_gunbroker(q):
    out = []
    # Primary: Playwright direct (bypasses Cloudflare with real browser)
    url = f"https://www.gunbroker.com/All/search?Keywords={urllib.parse.quote(q)}&Sort=4"
    _, links = pw_fetch(url, 6000)
    for title, href, txt in links:
        if "/item/" not in href:
            continue
        if len(title) < 5:
            continue
        price = clean_price(txt) or clean_price(title)
        if price:
            out.append(Listing(title, price, make_full_url(href, "https://www.gunbroker.com"), "gunbroker", description=txt[:400], ends_in=parse_ends(txt)))
    if len(out) > 0:
        print(f"  gunbroker (Playwright): {len(out)} for {q}")
        return out
    # Fallback: DuckDuckGo HTML (proven to work: 2+ links)
    print(f"  gunbroker Playwright 0, trying DDG fallback for {q}")
    try:
        ddg_url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(f"site:gunbroker.com/item {q}")
        r = requests.get(ddg_url, headers=HEADERS, timeout=20)
        soup = BeautifulSoup(r.text, "html.parser")
        for card in soup.select("div.result"):
            link = card.select_one("a.result__a")
            if not link:
                continue
            title = link.get_text(strip=True)
            href = link.get("href", "")
            real = ""
            if "uddg=" in href:
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                if "uddg" in qs:
                    real = urllib.parse.unquote(qs["uddg"][0])
            if "gunbroker.com" not in real:
                continue
            snippet = card.select_one("a.result__snippet")
            snippet_text = snippet.get_text() if snippet else ""
            price = clean_price(title + " " + snippet_text)
            if price:
                out.append(Listing(title, price, real, "gunbroker", description=snippet_text[:400]))
        print(f"  gunbroker (DDG fallback): {len(out)} for {q}")
    except Exception as e:
        print(f"  gunbroker DDG fallback failed: {e}")
    return out

def scrape_poulin(q):
    out = []
    for url in [f"https://www.poulinauctions.com/search?q={urllib.parse.quote(q)}"]:
        _, links = pw_fetch(url, 4000)
        for title, href, txt in links:
            if len(title) < 5:
                continue
            price = clean_price(txt)
            if not price:
                m = re.search(r"\$([\d,]+)\s*-\s*\$([\d,]+)", txt)
                if m:
                    price = float(m.group(1).replace(",", ""))
            if price:
                out.append(Listing(title, price, make_full_url(href, "https://www.poulinauctions.com"), "poulin", description=txt[:400], ends_in=parse_ends(txt)))
    print(f"  poulin: {len(out)} for {q}")
    return out

def scrape_rock_island(q):
    out = []
    url = f"https://www.rockislandauction.com/search/?q={urllib.parse.quote(q)}"
    _, links = pw_fetch(url, 5000)
    for title, href, txt in links:
        if len(title) < 5:
            continue
        price = clean_price(txt)
        if not price:
            m = re.search(r"Estimate.*?\$([\d,]+)", txt, re.I | re.S)
            if m:
                price = float(m.group(1).replace(",", ""))
        if price:
            out.append(Listing(title, price, make_full_url(href, "https://www.rockislandauction.com"), "rock_island", description=txt[:400], ends_in=parse_ends(txt)))
    print(f"  rock_island: {len(out)} for {q}")
    return out

def scrape_proxibid(q):
    out = []
    for url in [f"https://www.proxibid.com/search?q={urllib.parse.quote(q)}&sort=ending"]:
        _, links = pw_fetch(url, 5000)
        for title, href, txt in links:
            if "/lot/" not in href and "/auction/" not in href and "lot" not in title.lower():
                continue
            if len(title) < 5:
                continue
            price = clean_price(txt)
            if not price:
                m = re.search(r"(?:Current Bid|Starting Bid|Bid)\s*\$([\d,]+)", txt, re.I)
                if m:
                    price = float(m.group(1).replace(",", ""))
            if price:
                bids = re.search(r"(\d+)\s*bid", txt, re.I)
                desc = txt[:400] + (f" | {bids.group(1)} bids" if bids else "")
                out.append(Listing(title, price, make_full_url(href, "https://www.proxibid.com"), "proxibid", description=desc, ends_in=parse_ends(txt)))
    print(f"  proxibid: {len(out)} for {q}")
    return out

def scrape_hibid(q):
    out = []
    for url in [f"https://www.hibid.com/search?query={urllib.parse.quote(q)}&sort=ending"]:
        _, links = pw_fetch(url, 5000)
        for title, href, txt in links:
            if "/lot/" not in href and "/auction/" not in href:
                continue
            if len(title) < 5:
                continue
            price = clean_price(txt)
            if not price:
                m = re.search(r"(?:Current Bid|Starting Bid|Bid)\s*\$([\d,]+)", txt, re.I)
                if m:
                    price = float(m.group(1).replace(",", ""))
            if price:
                bids = re.search(r"(\d+)\s*bid", txt, re.I)
                desc = txt[:400] + (f" | {bids.group(1)} bids" if bids else "")
                out.append(Listing(title, price, make_full_url(href, "https://www.hibid.com"), "hibid", description=desc, ends_in=parse_ends(txt)))
    print(f"  hibid: {len(out)} for {q}")
    return out

def scrape_gunboards(q):
    out = []
    for url in [f"https://www.gunboards.com/forums/search.php?query={urllib.parse.quote(q)}&type=thread", "https://www.gunboards.com/forums/forumdisplay.php?f=20"]:
        _, links = pw_fetch(url, 4000)
        for title, href, txt in links:
            if "showthread" not in href:
                continue
            if not any(k in title.lower() for k in ["wts","fs:","for sale","sale","$","mauser","mosin","k98","carcano","enfield"]):
                continue
            price = clean_price(txt) or clean_price(title)
            if price:
                out.append(Listing(title, price, make_full_url(href, "https://www.gunboards.com/forums/"), "gunboards", description=txt[:400]))
    print(f"  gunboards: {len(out)} for {q}")
    return out

def scrape_cmp_forum(q):
    out = []
    for url in [f"https://forums.thecmp.org/search?query={urllib.parse.quote(q)}"]:
        _, links = pw_fetch(url, 4000)
        for title, href, txt in links:
            if "/thread/" not in href and "/topic/" not in href:
                continue
            if not any(k in title.lower() for k in ["wts","fs","for sale","$","garand","carbine","1903","mauser","mosin","k98"]):
                continue
            price = clean_price(txt) or clean_price(title)
            if price:
                out.append(Listing(title, price, make_full_url(href, "https://forums.thecmp.org"), "cmp_forum", description=txt[:400]))
    print(f"  cmp_forum: {len(out)} for {q}")
    return out

def scrape_ar15_ee(q):
    out = []
    url = f"https://www.ar15.com/forums/Equipment-Exchange/?q={urllib.parse.quote(q)}"
    _, links = pw_fetch(url, 4000)
    for title, href, txt in links:
        if "/forums/topic/" not in href and "/forums/" not in href:
            continue
        price = clean_price(txt) or clean_price(title)
        if price:
            out.append(Listing(title, price, make_full_url(href, "https://www.ar15.com"), "ar15_ee", description=txt[:400]))
    print(f"  ar15_ee: {len(out)} for {q}")
    return out

def scrape_akfiles(q):
    out = []
    for url in [f"https://www.akfiles.com/forums/search.php?query={urllib.parse.quote(q)}"]:
        _, links = pw_fetch(url, 4000)
        for title, href, txt in links:
            if "showthread" not in href:
                continue
            if not any(k in title.lower() for k in ["wts","fs","for sale","$","sks","mosin","ak","mauser"]):
                continue
            price = clean_price(txt) or clean_price(title)
            if price:
                out.append(Listing(title, price, make_full_url(href, "https://www.akfiles.com/forums/"), "akfiles", description=txt[:400]))
    print(f"  akfiles: {len(out)} for {q}")
    return out

def scrape_milsurp_forum(q):
    out = []
    for url in [f"https://www.surplusrifleforum.com/search.php?query={urllib.parse.quote(q)}"]:
        _, links = pw_fetch(url, 4000)
        for title, href, txt in links:
            if "showthread" not in href and "viewtopic" not in href:
                continue
            price = clean_price(txt) or clean_price(title)
            if price:
                out.append(Listing(title, price, make_full_url(href, "https://www.surplusrifleforum.com"), "milsurp_forum", description=txt[:400]))
    # Reddit r/milsurp via JSON (no Playwright needed)
    try:
        r = requests.get(f"https://www.reddit.com/r/milsurp/search.json?q={urllib.parse.quote(q)}&restrict_sr=1&sort=new", headers={"User-Agent": "surplus-hunter/1.0"}, timeout=15)
        if r.status_code == 200:
            data = r.json()
            for child in data.get("data", {}).get("children", []):
                post = child.get("data", {})
                title = post.get("title", "")
                if not any(k in title.lower() for k in ["wts","fs","for sale","$"]):
                    continue
                price = clean_price(title)
                if price:
                    out.append(Listing(title, price, f"https://www.reddit.com{post.get('permalink','')}", "milsurp_forum", description=post.get("selftext","")[:400]))
    except Exception as e:
        print(f"  milsurp reddit failed: {e}")
    print(f"  milsurp_forum: {len(out)} for {q}")
    return out

def scrape_vaguntrader(q):
    out = []
    for url in [f"https://www.vaguntrader.com/search?keywords={urllib.parse.quote(q)}", f"https://www.vaguntrader.com/category/rifles?search={urllib.parse.quote(q)}"]:
        _, links = pw_fetch(url, 4000)
        for title, href, txt in links:
            if len(title) < 5 or title.lower() in ["home","search","login","register","post an ad"]:
                continue
            if "wtb" in title.lower() and "wts" not in title.lower():
                continue
            price = clean_price(txt) or clean_price(title)
            if not price:
                continue
            loc = ""
            for city in ["Newport News","Hampton","Norfolk","Virginia Beach","Chesapeake","Richmond","Roanoke","Charlottesville","Fredericksburg","Lynchburg","Harrisonburg","Winchester","Danville","Blacksburg","Williamsburg","Yorktown","Suffolk","Portsmouth","Alexandria","Arlington","Fairfax"]:
                if city.lower() in txt.lower():
                    loc = city
                    break
            out.append(Listing(title, price, make_full_url(href, "https://www.vaguntrader.com"), "vaguntrader", location=loc, description=txt[:400]))
    print(f"  vaguntrader: {len(out)} for {q}")
    return out

SCRAPERS = {
    "armslist": scrape_armslist, "gunbroker": scrape_gunbroker, "poulin": scrape_poulin,
    "rock_island": scrape_rock_island, "proxibid": scrape_proxibid, "hibid": scrape_hibid,
    "gunboards": scrape_gunboards, "cmp_forum": scrape_cmp_forum, "ar15_ee": scrape_ar15_ee,
    "akfiles": scrape_akfiles, "milsurp_forum": scrape_milsurp_forum, "vaguntrader": scrape_vaguntrader,
}

# ============ SCORING ============
def score(l, cfg):
    text = (l.title + " " + l.description).lower()
    base = 3; reason = "Common surplus"
    for model, (r, note) in RARITY.items():
        if model.lower() in text:
            base = r; reason = f"{model}: {note}"; break
    boost = 0; reasons = [reason]
    if "all matching" in text:
        boost += 1.5; reasons.append("+Matching")
    if "no import" in text or "bring-back" in text or "bringback" in text:
        boost += 2.0; reasons.append("+No import / bring-back")
    if "antique" in text or "pre-1899" in text:
        boost += 1.0; reasons.append("+Antique")
    if "mitchell" in text:
        boost -= 2.0; reasons.append("-Mitchell's re-blued")
    if "sporter" in text or "drilled" in text:
        boost -= 1.5; reasons.append("-Sporterized")
    if "mismatched" in text or "non-matching" in text:
        boost -= 0.5; reasons.append("-Mismatched")
    urgency = 0.8 if (l.ends_in and "m" in l.ends_in and "d" not in l.ends_in) else (0.5 if (l.ends_in and "h" in l.ends_in) else 0)
    if l.source in ("proxibid","hibid"):
        reasons.append(f"+{l.source} estate auction - low starting bid")
        if "0 bid" in l.description.lower():
            urgency += 0.5; reasons.append("+0 bids - steal potential")
        m = re.search(r"(\d+)\s*bids", l.description.lower())
        if m and int(m.group(1)) > 10:
            reasons.append(f"-{m.group(1)} bids already - bidding war")
    if l.source in ("gunboards","cmp_forum","ar15_ee","akfiles","milsurp_forum"):
        reasons.append(f"+{l.source} forum - collector seller, no premium")
        if "obo" in text:
            reasons.append("+OBO - negotiable")
    if l.source == "vaguntrader":
        reasons.append("+VaGunTrader - VA private sale, no shipping / no transfer fee")
        nearby = [c.lower() for c in cfg.get("nearby_cities", [])]
        loc_text = (l.location + " " + l.description).lower()
        if any(c in loc_text for c in nearby):
            reasons.append(f"+NEAR YOU - {l.location} - face-to-face, no shipping")
            urgency += 0.5
        if "trade" in loc_text or "obo" in loc_text:
            reasons.append("+Trade / OBO - negotiable")
    if l.source == "gunbroker":
        reasons.append("+GunBroker via Playwright - real browser, bypasses Cloudflare")
    rarity = max(1, min(10, base + boost))
    value = min(10, rarity * (1000 / max(l.price, 1)) * 10)
    deal = (rarity * 0.6) + (value * 0.4) + urgency
    l.rarity = round(rarity, 1); l.value = round(value, 1); l.deal = round(deal, 1)
    l.reasoning = " | ".join(reasons)
    # Optional AI scoring
    if os.getenv("OPENAI_API_KEY"):
        try:
            from openai import OpenAI
            client = OpenAI()
            prompt = f'Score surplus listing. JSON only: {{"rarity":1-10,"value":1-10,"reasoning":"2 sentences"}} Title: {l.title} Price: ${l.price} Source: {l.source} Ends: {l.ends_in} Desc: {l.description[:800]}'
            resp = client.chat.completions.create(model="gpt-4o-mini", messages=[{"role":"user","content":prompt}], response_format={"type":"json_object"}, temperature=0.1)
            d = json.loads(resp.choices[0].message.content)
            l.rarity = float(d["rarity"]); l.value = float(d["value"])
            l.deal = round((l.rarity*0.6 + l.value*0.4 + urgency), 1)
            l.reasoning = d["reasoning"]
        except Exception as e:
            print(f"AI failed, using rules: {e}")
    return l

# ============ EMAIL ONLY ============
def send_email(subj, body, cfg):
    user = os.getenv("SMTP_USER", cfg.get("smtp_user",""))
    pw = os.getenv("SMTP_PASS","")
    to = os.getenv("ALERT_EMAIL", cfg.get("alert_email", user))
    if not all([user, pw, to]):
        print("Email skipped - set SMTP_USER, SMTP_PASS, ALERT_EMAIL")
        return False
    try:
        msg = MIMEMultipart()
        msg["From"] = user; msg["To"] = to; msg["Subject"] = subj
        msg.attach(MIMEText(body, "plain"))
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
            s.login(user, pw); s.sendmail(user, to, msg.as_string())
        print(f"Email sent to {to}: {subj}")
        return True
    except Exception as e:
        print(f"Email failed: {e}")
        return False

def alert_batch(deals, cfg):
    if not deals:
        return
    if len(deals) == 1:
        l = deals[0]
        subj = f"DEAL {l.deal}/10 - ${l.price:.0f} {l.title[:50]}"
        body = f"""Surplus Hunter Playwright - New Deal

Deal: {l.deal}/10 | Rarity: {l.rarity}/10 | Value: {l.value}/10
Title: {l.title}
Price: ${l.price:.0f}
Source: {l.source} | Location: {l.location or '-'} | Ends: {l.ends_in or 'Buy Now'}

Why: {l.reasoning}

Link: {l.url}

---
Surplus Hunter Playwright - Watching ${cfg['min_price']:.0f}-${cfg['max_price']:.0f}
VaGunTrader = VA private sale, no shipping/transfer. Proxibid/HiBid = add ~25% for buyer's premium.
GunBroker via Playwright - real browser, bypasses Cloudflare.
"""
    else:
        subj = f"{len(deals)} Rare Surplus Deals - ${cfg['min_price']:.0f}-${cfg['max_price']:.0f} - Playwright"
        body = f"Surplus Hunter Playwright - {len(deals)} New Deals\n\n"
        for l in deals:
            body += f"Deal {l.deal} | Rarity {l.rarity} | ${l.price:.0f} | {l.title}\n{l.source} | {l.location or ''} | Ends: {l.ends_in or 'Buy Now'}\n{l.reasoning}\n{l.url}\n\n"
    send_email(subj, body, cfg)

def run_once(cfg, use_ai=True, do_alert=True):
    print(f"\n[{datetime.now().strftime('%Y-%m-%d %H:%M')}] Surplus Hunter PLAYWRIGHT - Hunting ${cfg['min_price']:.0f}-${cfg['max_price']:.0f} | {', '.join(cfg['queries'])} | {', '.join(cfg['sources'])}")
    seen = set()
    if os.path.exists(cfg["seen_file"]):
        try:
            seen = set(json.load(open(cfg["seen_file"])))
        except:
            seen = set()
    all_l = []
    for q in cfg["queries"]:
        for src in cfg["sources"]:
            if src in SCRAPERS:
                print(f"  {src}: {q}")
                try:
                    all_l += SCRAPERS[src](q)
                except Exception as e:
                    print(f"  {src} failed: {e}")
    uniq = []; s = set()
    for l in all_l:
        k = (l.title.lower()[:60], l.price, l.source)
        if k not in s:
            s.add(k); uniq.append(l)
    print(f"Found {len(uniq)} listings total")
    in_range = [l for l in uniq if cfg["min_price"] <= l.price <= cfg["max_price"]]
    over_range = [l for l in uniq if l.price > cfg["max_price"]]
    scored = sorted([score(l, cfg) for l in in_range], key=lambda x: x.deal, reverse=True)
    rare_over = [l for l in [score(l, cfg) for l in over_range] if l.rarity >= cfg["rarity_threshold"]]
    rare_over.sort(key=lambda x: x.rarity, reverse=True)
    new_deals = []
    for l in scored:
        k = f"{l.title}|{l.price}|{l.source}"
        if k not in seen and l.deal >= cfg["deal_threshold"]:
            new_deals.append(l)
        seen.add(k)
    json.dump(list(seen), open(cfg["seen_file"], "w"))
    print("\n" + "="*110)
    print(f"TOP DEALS ${cfg['min_price']:.0f}-${cfg['max_price']:.0f} - PLAYWRIGHT")
    print("="*110)
    for l in scored[:25]:
        flag = "🔥" if l.deal >= cfg["deal_threshold"] else "  "
        print(f"{flag} Deal {l.deal:<4} Rarity {l.rarity:<4} ${l.price:<6.0f} {l.title[:60]}")
        print(f"   {l.source} Ends: {l.ends_in or 'Buy Now'} Loc: {l.location or '-'} - {l.url}")
        print(f"   {l.reasoning}")
    if rare_over:
        print(f"\n--- RARE BUT OVER BUDGET (Rarity >= {cfg['rarity_threshold']}) ---")
        for l in rare_over[:5]:
            print(f"  Rarity {l.rarity} ${l.price:.0f} {l.title} - {l.url}")
    json.dump([asdict(l) for l in scored], open(cfg["results_file"], "w"), indent=2)
    print(f"\nSaved {len(scored)} to {cfg['results_file']}")
    if do_alert and new_deals:
        print(f"\nEmailing {len(new_deals)} new deals")
        alert_batch(new_deals, cfg)
    elif do_alert:
        print("\nNo new deals >= threshold - no email.")
    return scored

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--min", type=float, default=None)
    p.add_argument("--max", type=float, default=None)
    p.add_argument("--query", type=str, default=None)
    p.add_argument("--config", type=str, default="config.json")
    p.add_argument("--once", action="store_true")
    p.add_argument("--watch", action="store_true")
    p.add_argument("--test-email", action="store_true")
    p.add_argument("--no-ai", action="store_true")
    args = p.parse_args()
    cfg = load_config()
    if args.min is not None:
        cfg["min_price"] = args.min
    if args.max is not None:
        cfg["max_price"] = args.max
    if args.query:
        cfg["queries"] = [q.strip() for q in args.query.split(",")]
    if args.test_email:
        send_email("Test from Surplus Hunter Playwright - Email works.", "If you got this, Playwright email alerts are working.", cfg)
        return
    if args.watch:
        print(f"Watch mode: every {cfg['check_interval_minutes']} min, email if deal >= {cfg['deal_threshold']}")
        while True:
            try:
                run_once(cfg, use_ai=not args.no_ai, do_alert=True)
            except Exception as e:
                print(f"Run failed: {e}")
            print(f"Sleeping {cfg['check_interval_minutes']} min...")
            time.sleep(cfg["check_interval_minutes"] * 60)
    else:
        run_once(cfg, use_ai=not args.no_ai, do_alert=True)

if __name__ == "__main__":
    main()