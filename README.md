import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

DEFAULT_COOKIES = (
    "_ttp=2ZXlF5shyRAkePTCmOSF4uzMNj0; tiktok_webapp_theme_source=auto; "
    "tta_attr_id_mirror=0.1786117873.7671317849337364488; "
    "living_user_id=114205709653; tiktok_webapp_theme=dark; "
    "delay_guest_mode_vid=5; tt_ticket_guard_has_set_public_key=1; "
    "s_v_web_id=verify_mx9cz0ew_AJumEfgk_H7Qw_4Jzb_9Eyr_FPPKX3jgivXX; "
    "passport_fe_beating_status=true; "
    'g_state={"i_l":0,"i_ll":1796411515269,"i_b":"MRCWjFw5FG7YLh/gbUYK/DPBmtsQet5MspBKGYZ9KTc","i_e":{"enable_itp_optimization":24},"i_et":1796411515269}; '
    "last_login_method=email; "
    "last_visited_page=%7B%22lastPage%22%3A%22personal_homepage%22%2C%22lastPageAt%22%3A1796412402072%7D; "
    "msToken=hr_-ObdkqUWZqFf5bQ4J94k5jmLC_RrEUp3TCb6Jjr3KQ45S4zAyzYW9_Lty587a6t0jmhEGy9Yty-aTxuCUEBPB2EoNobt-A4zOtbfM9gFOvAoy5YvAwBRCi1q1ig5QbAMOIHF2NSdxGVGPyLwLkNZC5U43ghjwerr-S8dw; "
    "msToken=fK-h2Ku5IagvRWhKrhgkOb6e2P0aEDE6O2RvWgzd8ol2XqFmcIa2C-iKoHJXebeTYH3zmRw9KSaudh8pETVzhkZDmItifsw3TdHNrZSnyhR03wIktgKzaGglD0uxDIIPKlYFXeDVk5ieCYsT8JTlyRu3TuAj3fVHrukfwbE5"
)

COOKIE_STR = os.getenv("TIKTOK_COOKIES", DEFAULT_COOKIES)
REPLY_TEXT = os.getenv("REPLY_TEXT", "Salam! Mesajınız üçün təşəkkür edirik, ən qısa zamanda cavablandıracağıq.")
CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL", "20"))
HEADLESS = os.getenv("HEADLESS", "true").lower() == "true"
PORT = int(os.getenv("PORT", "10000"))

REPLIED_FILE = "replied_users.json"


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format, *args):
        return


def start_health_server():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), HealthHandler)
    print(f"[PORT] HTTP server 0.0.0.0:{PORT} üzərində başladıldı.", flush=True)
    server.serve_forever()


def load_replied() -> set:
    if os.path.exists(REPLIED_FILE):
        try:
            with open(REPLIED_FILE, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            return set()
    return set()


def save_replied(replied: set) -> None:
    with open(REPLIED_FILE, "w", encoding="utf-8") as f:
        json.dump(list(replied), f, ensure_ascii=False, indent=2)


def parse_cookies(raw_cookie: str) -> list:
    cookies = []
    raw_cookie = (raw_cookie or "").strip()
    if not raw_cookie:
        return cookies

    if raw_cookie.startswith("["):
        data = json.loads(raw_cookie)
        for item in data:
            cookies.append({
                "name": item["name"],
                "value": item["value"],
                "domain": item.get("domain", ".tiktok.com"),
                "path": item.get("path", "/"),
            })
        return cookies

    for part in raw_cookie.split(";"):
        part = part.strip()
        if "=" in part:
            name, value = part.split("=", 1)
            cookies.append({
                "name": name.strip(),
                "value": value.strip(),
                "domain": ".tiktok.com",
                "path": "/",
            })
    return cookies


def build_reply(incoming_text: str) -> str:
    msg = (incoming_text or "").lower()
    if any(k in msg for k in ["qiymət", "neçəyə", "necye", "ödəniş"]):
        return "Qiymətlər və detallar barədə buradan ətraflı məlumat verə bilərik. Hansı xidmət maraqlandırır?"
    if any(k in msg for k in ["salam", "selam", "hi", "hello"]):
        return f"Salam! {REPLY_TEXT}"
    return REPLY_TEXT


def process_chat_list(page, replied: set, prefix: str = "main"):
    unread_selectors = [
        "[data-e2e='chat-item']",
        "div[class*='chat-item']",
        "li[class*='conversation']",
    ]
    chats = []
    for sel in unread_selectors:
        found = page.locator(sel)
        if found.count() > 0:
            chats = [found.nth(i) for i in range(found.count())]
            break

    print(f"[YOXLANIŞ:{prefix}] Tapılan söhbət sayı: {len(chats)}", flush=True)

    for idx, chat in enumerate(chats):
        try:
            text_block = chat.inner_text()
            lines = [ln.strip() for ln in text_block.splitlines() if ln.strip()]
            first_line = lines[0] if lines else str(idx)
            last_line = lines[-1] if lines else ""

            has_badge = (
                chat.locator("[class*='unread'], [data-e2e*='unread']").count() > 0
                or bool(re.search(r"\b\d+\b", last_line))
                or prefix == "requests"
            )
            chat_key = f"{prefix}_{idx}_{first_line}"

            if has_badge and chat_key not in replied:
                chat.click()
                time.sleep(2)

                msg_bubbles = page.locator("[data-e2e='chat-msg-content'], div[class*='message-text']")
                last_incoming = ""
                if msg_bubbles.count() > 0:
                    last_incoming = msg_bubbles.nth(msg_bubbles.count() - 1).inner_text().strip()

                reply = build_reply(last_incoming)

                input_box = page.locator(
                    "textarea[placeholder*='Message'], "
                    "div[contenteditable='true'], "
                    "[data-e2e='chat-input'] textarea"
                ).first
                input_box.click()
                input_box.fill(reply)
                time.sleep(0.5)
                input_box.press("Enter")

                replied.add(chat_key)
                save_replied(replied)
                print(f"[CAVAB VERİLDİ] {chat_key} -> {reply}", flush=True)
                time.sleep(2)
        except Exception as inner_err:
            print(f"[SÖHBƏT XƏTASI:{prefix}] {inner_err}", flush=True)


def open_message_requests_if_present(page) -> bool:
    req_locators = page.locator(
        "text=/Message requests/i, text=/Mesaj istəkləri/i, text=/Requests/i, [data-e2e*='request']"
    )
    print(f"[İSTƏKLƏR] Uyğun element sayı: {req_locators.count()}", flush=True)
    if req_locators.count() > 0:
        try:
            req_locators.first.click()
            time.sleep(2)
            return True
        except Exception as e:
            print(f"[İSTƏKLƏR XƏTASI] {e}", flush=True)
            return False
    return False


def run_bot():
    if not COOKIE_STR:
        raise ValueError("TIKTOK_COOKIES boşdur! Cookie sətrini əlavə edin.")

    replied = load_replied()
    cookies = parse_cookies(COOKIE_STR)
    print(f"[COOKIE] Yüklənən cookie sayı: {len(cookies)}", flush=True)

    with sync_playwright() as p:
        print("[PLAYWRIGHT] Chromium başladılır...", flush=True)
        browser = p.chromium.launch(headless=HEADLESS)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1366, "height": 850},
        )
        context.add_cookies(cookies)
        page = context.new_page()

        print("[BAŞLADI] TikTok mesaj səhifəsi açılır...", flush=True)
        page.goto("https://www.tiktok.com/messages", wait_until="domcontentloaded", timeout=60000)
        time.sleep(5)

        while True:
            try:
                current_url = page.url
                title = page.title()
                print(f"[DÖVR] URL: {current_url} | Başlıq: {title}", flush=True)

                if "login" in current_url.lower():
                    print("[XƏBƏRDARLIQ] Sessiya login səhifəsinə düşdü. Tam (HttpOnly daxil) cookie lazımdır.", flush=True)
                    time.sleep(CHECK_INTERVAL)
                    continue

                process_chat_list(page, replied, prefix="main")

                if open_message_requests_if_present(page):
                    process_chat_list(page, replied, prefix="requests")
                    page.goto("https://www.tiktok.com/messages", wait_until="domcontentloaded", timeout=60000)
                    time.sleep(3)

            except Exception as loop_err:
                print(f"[DÖVR XƏTASI] {loop_err}", flush=True)

            time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    threading.Thread(target=start_health_server, daemon=True).start()
    run_bot()
