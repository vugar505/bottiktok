import json
import os
import re
import time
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

REPLIED_FILE = "replied_users.json"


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


def run_bot():
    if not COOKIE_STR:
        raise ValueError("TIKTOK_COOKIES boşdur! Cookie sətrini əlavə edin.")

    replied = load_replied()
    cookies = parse_cookies(COOKIE_STR)

    with sync_playwright() as p:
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

        page.goto("https://www.tiktok.com/messages", wait_until="domcontentloaded", timeout=60000)
        time.sleep(5)

        while True:
            try:
                if "login" in page.url.lower():
                    print("[XƏBƏRDARLIQ] Sessiya login səhifəsinə düşdü. Tam (HttpOnly daxil) cookie lazımdır.")
                    time.sleep(CHECK_INTERVAL)
                    continue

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

                for idx, chat in enumerate(chats):
                    try:
                        text_block = chat.inner_text()
                        has_badge = (
                            chat.locator("[class*='unread'], [data-e2e*='unread']").count() > 0
                            or bool(re.search(r"\b\d+\b", text_block.splitlines()[-1] if text_block.splitlines() else ""))
                        )
                        chat_key = f"chat_{idx}_{text_block.splitlines()[0] if text_block.splitlines() else idx}"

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
                            print(f"[CAVAB VERİLDİ] {chat_key} -> {reply}")
                            time.sleep(2)
                    except Exception as inner_err:
                        print(f"[SÖHBƏT XƏTASI] {inner_err}")

            except Exception as loop_err:
                print(f"[DÖVR XƏTASI] {loop_err}")

            time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    run_bot()
