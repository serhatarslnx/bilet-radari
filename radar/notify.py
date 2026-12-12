"""Bildirimler: Telegram, e-posta (SMTP) ve ntfy.sh. Hangisinin ortam değişkeni varsa o kullanılır."""
from __future__ import annotations

import html
import os
import smtplib
import ssl
from email.message import EmailMessage

import requests

from .providers.base import log

MONTHS = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]


def fmt_date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{int(d)} {MONTHS[int(m) - 1]}"


def fmt_money(v: float, cur: str) -> str:
    s = f"{v:,.0f}".replace(",", ".")
    return f"{s} {'₺' if cur == 'TRY' else cur}"


def fmt_range(a: str, b: str) -> str:
    ya, ma, da = a.split("-")
    yb, mb, db = b.split("-")
    if ma == mb:
        return f"{int(da)}–{int(db)} {MONTHS[int(mb) - 1]}"
    return f"{fmt_date(a)} – {fmt_date(b)}"


def option_line(o: dict, cur: str) -> str:
    legs = "; ".join(
        f"{fmt_date(l['date'])} {l.get('depart') or ''} {l.get('carrier') or ''}".strip() for l in o["legs"]
    )
    extra = " (tren fiyatı hariç)" if o.get("missing_prices") else ""
    return f"{fmt_range(o['start'], o['end'])}, {o['total_days']} gün: {fmt_money(o['total'], cur)}{extra}\n  {legs}"


def build_message(trip_name: str, reason: str, result: dict, cur: str, app_url: str = "") -> tuple[str, str]:
    """(başlık, düz metin gövde)"""
    head = result.get("headline")
    title = f"✈️ {trip_name}: {fmt_money(head['total'], cur)}" if head else f"✈️ {trip_name}"
    lines = [reason]
    if head:
        lines.append(" → ".join(head["places"]))
    lines.append("")
    for g in result.get("groups", [])[:6]:
        if not g["options"]:
            continue
        lines.append(f"• {g['label']}")
        lines.append("  " + option_line(g["options"][0], cur).replace("\n", "\n  "))
    if app_url:
        lines += ["", f"Tüm seçenekler: {app_url}"]
    return title, "\n".join(lines)


def send_all(title: str, body: str, app_url: str = "") -> list[str]:
    sent, errors = [], []
    tg_token, tg_chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if tg_token and tg_chat:
        try:
            text = f"<b>{html.escape(title)}</b>\n{html.escape(body)}"
            r = requests.post(f"https://api.telegram.org/bot{tg_token}/sendMessage",
                              json={"chat_id": tg_chat, "text": text[:4000], "parse_mode": "HTML",
                                    "disable_web_page_preview": True}, timeout=20)
            r.raise_for_status()
            sent.append("telegram")
        except Exception as e:  # noqa: BLE001
            errors.append(f"telegram: {e}")

    topic = os.environ.get("NTFY_TOPIC")
    if topic:
        try:
            server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
            headers = {"Title": title.encode("utf-8"), "Tags": "airplane"}
            if app_url:
                headers["Click"] = app_url
            r = requests.post(f"{server}/{topic}", data=body.encode("utf-8"), headers=headers, timeout=20)
            r.raise_for_status()
            sent.append("ntfy")
        except Exception as e:  # noqa: BLE001
            errors.append(f"ntfy: {e}")

    host, to = os.environ.get("SMTP_HOST"), os.environ.get("MAIL_TO")
    if host and to:
        try:
            msg = EmailMessage()
            msg["Subject"] = title
            msg["From"] = os.environ.get("MAIL_FROM") or os.environ.get("SMTP_USER") or to
            msg["To"] = to
            msg.set_content(body)
            port = int(os.environ.get("SMTP_PORT", "465"))
            user, pwd = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASSWORD")
            if port == 465:
                with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=30) as s:
                    if user:
                        s.login(user, pwd or "")
                    s.send_message(msg)
            else:
                with smtplib.SMTP(host, port, timeout=30) as s:
                    s.starttls(context=ssl.create_default_context())
                    if user:
                        s.login(user, pwd or "")
                    s.send_message(msg)
            sent.append("email")
        except Exception as e:  # noqa: BLE001
            errors.append(f"email: {e}")
    for e in errors:
        log.warning("Bildirim gönderilemedi: %s", e)
    return sent


def decide(trip, result: dict, prev: dict | None, settings: dict) -> str | None:
    """Bildirim gerekiyorsa nedenini döndürür."""
    head = result.get("headline")
    if not head:
        return None
    rules = settings.get("notify", {})
    cur = settings["currency"]
    price = head["total"]
    if prev is None or prev.get("fingerprint") != trip.fingerprint():
        return "İlk tarama sonucu hazır." if rules.get("on_first_result", True) else None
    last = prev.get("last_price")
    low = prev.get("all_time_low")
    # Düşüşü son bildirilen fiyata göre ölç: saatlik taramada fiyat inip çıktıkça aynı düşüş tekrar bildirilmesin
    ref = prev.get("last_notified_price") or last
    if trip.target_price and price <= trip.target_price and (last is None or last > trip.target_price):
        return f"🎯 Hedef fiyatın ({fmt_money(trip.target_price, cur)}) altına indi!"
    if rules.get("on_new_low", True) and low is not None and price < low:
        return f"📉 Yeni en düşük fiyat (önceki en düşük {fmt_money(low, cur)})."
    pct = float(rules.get("drop_percent", 5) or 0)
    if ref and pct > 0 and price <= ref * (1 - pct / 100):
        return f"📉 Fiyat düştü: {fmt_money(ref, cur)} → {fmt_money(price, cur)}."
    if rules.get("daily_summary"):
        return "Günlük özet."
    return None
