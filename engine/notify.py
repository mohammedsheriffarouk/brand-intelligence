"""Notifications: Email (SMTP — Gmail App Password or any SMTP) and Telegram Bot.
Secrets from env only: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, EMAIL_TO, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID.
Never sends the same report twice (Logs/notifications_sent.json)."""
import html, json, os, smtplib
from datetime import datetime
from zoneinfo import ZoneInfo
from email.message import EmailMessage
from pathlib import Path

from . import net
from .analyze import MENA
from .arabic import GEO_AR as GEO, PRIORITY_AR as PR, TYPE_AR as TY
from .report import copyright_year
from .config import settings

ROOT = Path(__file__).resolve().parent.parent
SENT = ROOT / "Logs" / "notifications_sent.json"
E = html.escape


def _sent():
    return json.loads(SENT.read_text()) if SENT.exists() else {}


def _mark(key):
    d = _sent()
    d[key] = True
    SENT.parent.mkdir(exist_ok=True)
    SENT.write_text(json.dumps(d, indent=1))


def report_url(rep):
    base = settings()["notifications"].get("report_base_url") or os.getenv("PAGES_URL", "")
    return f"{base.rstrip('/')}/{rep['folder']}/{rep['fname']}.html" if base else ""


def _h(n):
    return n.get("headline_ar") or n["headline"]


FONT = "'Noto Sans Arabic','Segoe UI',Tahoma,Arial,sans-serif"
LATIN = "'Noto Sans','Segoe UI',Arial,sans-serif"


def asset_url(name):
    base = settings()["notifications"].get("report_base_url") or os.getenv("PAGES_URL", "")
    return f"{base.rstrip('/')}/assets/{name}" if base else ""


def _item(n, i):
    """One story row: Mohamed Sherif Documents style (red number, 1px line, no radius, no shadow)."""
    if n.get("summary_ar"):
        summ = E(n["summary_ar"])
    elif n.get("short_summary") and not n["short_summary"].startswith("No summary"):
        summ = f'<span dir="ltr" style="display:block;text-align:left;font-family:{LATIN};font-size:13px;color:#424245">{E(n["short_summary"])}</span>'
    else:
        summ = ""
    en = (f'<div dir="ltr" style="font-family:{LATIN};font-size:12.5px;line-height:1.45;color:#6E6E73;text-align:left;margin:2px 0 6px">'
          f'{E(n["headline"])}</div>') if n.get("headline_ar") else ""
    img = (f'<td width="112" valign="top" style="padding:16px 14px 16px 0"><img src="{E(n["image_url"])}" width="112" '
           f'style="display:block;width:112px;height:84px;object-fit:cover;background:#F5F5F7" alt=""></td>') if n.get("image_url") else ""
    geo = " · ".join(E(GEO.get(g, g)) for g in n["geography"][:2])
    return (f'<tr><td style="border-bottom:1px solid #D2D2D7"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
            f'<td width="34" valign="top" style="padding:16px 0;font-family:{LATIN};font-size:17px;font-weight:300;color:#D01A00">{i:02d}</td>'
            f'<td valign="top" style="padding:16px 0;font-family:{FONT};font-size:14px;line-height:1.75;color:#424245">'
            f'<a href="{E(n["url"])}" style="font-size:16px;font-weight:600;line-height:1.5;color:#111111;text-decoration:none">{E(_h(n))}</a>{en}'
            f'<div style="font-size:12px;color:#6E6E73;margin-bottom:4px"><span style="color:#111111">{E(TY.get(n["news_type"][:3], n["news_type"]))}</span>'
            f' · {E(n["source_name"])} · {E(n["pub_display"])}{(" · " + geo) if geo else ""}</div>'
            f'{("<div>" + summ + "</div>") if summ else ""}'
            f'<div style="margin-top:4px"><b style="color:#111111;font-weight:600">ليه مهم:</b> {E(n.get("why_ar") or "")}</div>'
            f'<a href="{E(n["url"])}" style="display:inline-block;margin-top:6px;font-size:13px;font-weight:600;color:#D01A00;text-decoration:none">اقرأ الخبر الأصلي ‹</a>'
            f'</td>{img}</tr></table></td></tr>')


def _sec(title, items, start):
    head = (f'<tr><td style="padding:26px 0 2px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
            f'<td style="white-space:nowrap;font-family:{FONT};font-size:13px;font-weight:600;color:#D01A00;padding-left:10px">◂&nbsp; {title}</td>'
            f'<td width="100%" style="border-bottom:1px solid #D2D2D7;font-size:0;line-height:0">&nbsp;</td></tr></table></td></tr>')
    if not items:
        return head + f'<tr><td style="padding:10px 0;font-family:{FONT};font-size:13px;color:#6E6E73">مافيش أخبار مهمة النهارده.</td></tr>', start
    rows = "".join(_item(n, start + k) for k, n in enumerate(items))
    return head + rows, start + len(items)


def email_html(rep):
    from urllib.parse import quote
    rows, url = rep["rows"], report_url(rep)
    kind_ar = {"daily": "النشرة اليومية", "weekly": "التقرير الأسبوعي", "monthly": "التقرير الشهري"}[rep["kind"]]
    kind_en = {"daily": "Daily Brief", "weekly": "Weekly Report", "monthly": "Monthly Report"}[rep["kind"]]
    by = lambda c: [r for r in rows[5:] if r["main_category"] == c][:3]
    stats = [(len(rows), "خبر"), (len(rep["high"]), "أولوية عالية"), (len(rep["mena"]), "إقليمي"), (len(rep["tools"]), "أدوات و AI")]
    stat_cells = "".join(f'<td width="25%" align="center" style="padding:14px 0;font-family:{FONT}"><div style="font-family:{LATIN};font-size:30px;font-weight:300;line-height:1.1;color:#111111">{v}</div>'
                         f'<div style="font-size:12px;color:#6E6E73">{k}</div></td>' for v, k in stats)
    lead = rows[0] if rows else None
    exec_lines = [f'<b style="color:#111111">{len(rows)} خبر مهم</b> من أصل {rep["collected"]} خبر اتجمعوا.']
    if lead:
        exec_lines.append(f"الخبر الأبرز: {E(_h(lead))}.")
    if rep["mena"]:
        exec_lines.append(f"أهم خبر إقليمي: {E(_h(rep['mena'][0]))}.")
    if rep["tools"]:
        exec_lines.append(f"أهم تحديث أدوات و AI: {E(_h(rep['tools'][0]))}.")
    share = ""
    if url:
        wa = "https://wa.me/?text=" + quote(f"Brand Intelligence · {kind_ar} · {rep['label']}\n{url}")
        li = "https://www.linkedin.com/sharing/share-offsite/?url=" + quote(url)
        share = (f'<tr><td style="padding:18px 0 4px"><table role="presentation" cellpadding="0" cellspacing="0"><tr>'
                 f'<td style="background:#FB2203"><a href="{url}" style="display:inline-block;padding:14px 26px;font-family:{FONT};font-size:17px;font-weight:700;color:#ffffff;text-decoration:none">افتح التقرير الكامل</a></td>'
                 f'<td width="10"></td><td style="border:1px solid #000000"><a href="{wa}" style="display:inline-block;padding:13px 18px;font-family:{LATIN};font-size:14px;font-weight:600;color:#000000;text-decoration:none">WhatsApp</a></td>'
                 f'<td width="10"></td><td style="border:1px solid #000000"><a href="{li}" style="display:inline-block;padding:13px 18px;font-family:{LATIN};font-size:14px;font-weight:600;color:#000000;text-decoration:none">LinkedIn</a></td>'
                 f'</tr></table><div style="font-family:{FONT};font-size:12px;color:#6E6E73;margin-top:8px">التقرير الكامل مرفق PDF، وتقدر تشاركه باللينك أو بزرار WhatsApp و LinkedIn.</div></td></tr>')
    body, i = "", 1
    for title, items in (("أهم الأخبار", rows[:5]), ("البراندنج وإعادة الهوية", by("Branding & Rebranding")),
                         ("الأثر التجاري وقيمة العلامة", by("Business Impact & Brand Value")),
                         ("الأدوات والذكاء الاصطناعي", by("Tools & AI Updates")),
                         ("الشرق الأوسط والخليج ومصر", [r for r in rep["mena"] if r not in rows[:5]][:3])):
        if items or title == "أهم الأخبار":
            part, i = _sec(title, items, i)
            body += part
    head_img = asset_url("head_email.jpg") + f"?v={copyright_year()}"
    foot_img = asset_url("foot_bg.jpg")
    issue = "BI-" + datetime.now(ZoneInfo(settings()["timezone"])).strftime("%y%m%d")
    return f'''<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light only"><title>{kind_ar}</title></head>
<body style="margin:0;padding:0;background:#F5F5F7">
<div style="display:none;max-height:0;overflow:hidden">{E(_h(lead)) if lead else kind_ar}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#F5F5F7"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="width:100%;max-width:640px;background:#ffffff;border:1px solid #D2D2D7" dir="rtl">
<tr><td style="background:#8C8B8B;font-size:0;line-height:0"><img src="{head_img}" width="640" alt="Mohamed Sherif · Brand Intelligence" style="display:block;width:100%;max-width:640px;height:auto"></td></tr>
<tr><td style="padding:30px 32px 6px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">
<tr><td style="font-family:{FONT};font-size:34px;font-weight:300;line-height:1.3;color:#111111">{kind_ar}</td></tr>
<tr><td dir="ltr" style="text-align:right;font-family:{LATIN};font-size:12px;font-weight:600;letter-spacing:.12em;text-transform:uppercase;color:#D01A00">Brand Intelligence · {kind_en}</td></tr>
<tr><td style="padding-top:8px;font-family:{FONT};font-size:13px;color:#6E6E73">{E(rep["label"])} · العدد <bdi>{issue}</bdi></td></tr>
<tr><td style="padding-top:18px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-top:1px solid #D2D2D7;border-bottom:1px solid #D2D2D7"><tr>{stat_cells}</tr></table></td></tr>
<tr><td style="padding-top:18px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td style="background:#F5F5F7;padding:16px 20px;font-family:{FONT};font-size:14.5px;line-height:1.75;color:#424245">{"<br>".join(exec_lines)}</td></tr></table></td></tr>
{share}
{body}
</table></td></tr>
<tr><td style="background:#3A0C06 url({foot_img}) center/cover;padding:18px 32px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" dir="ltr"><tr>
<td style="font-family:{LATIN};font-size:12px;color:#ffffff"><a href="https://mohamed-sherif.com" style="color:#ffffff;text-decoration:none">mohamed-sherif.com</a></td>
<td align="right" style="font-family:{LATIN};font-size:12px;font-weight:600;letter-spacing:.12em;text-transform:uppercase;color:#ffffff">&copy; {copyright_year()} Mohamed Sherif</td></tr></table></td></tr>
</table>
<div style="font-family:{FONT};font-size:11px;color:#6E6E73;padding-top:12px;max-width:640px">بيوصلك كل يوم الساعة {settings().get("send_time", "08:00")} الصبح بتوقيت القاهرة. الملخصات مختصرة أو مترجمة، فارجع للمصدر الأصلي قبل النشر.</div>
</td></tr></table></body></html>'''


def send_email(rep, log=print):
    cfg = settings()["notifications"]
    key = f"email:{rep['fname']}"
    smtp_ok = all(os.getenv(k) for k in ["SMTP_USER", "SMTP_PASSWORD", "EMAIL_TO"])
    script_ok = os.getenv("SHEETS_WEBAPP_URL") and os.getenv("SHEETS_SECRET")
    if not cfg["email_enabled"] or not (smtp_ok or script_ok):
        log("[email] skipped: disabled, or neither SMTP nor Apps Script (SHEETS_WEBAPP_URL/SECRET) configured")
        return "skipped"
    if _sent().get(key):
        log("[email] already sent for this report — no duplicate")
        return "duplicate-prevented"
    if not rep["rows"] and not cfg["send_empty_status_email"]:
        log("[email] nothing meaningful; status email disabled")
        return "skipped-empty"
    kind_ar = {"daily": "النشرة اليومية", "weekly": "التقرير الأسبوعي", "monthly": "التقرير الشهري"}[rep["kind"]]
    subject = f"Brand Intelligence · {kind_ar} · {rep['label']}"
    if not smtp_ok:   # send through the Google Apps Script web app (MailApp, from the user's own Gmail)
        import base64
        pdf = rep.get("pdf")
        payload = {"secret": os.environ["SHEETS_SECRET"], "action": "email", "to": os.getenv("EMAIL_TO", ""),
                   "subject": subject, "html": email_html(rep), "text": f"{len(rep['rows'])} stories. {report_url(rep)}",
                   "pdf_name": Path(pdf).name if pdf and Path(pdf).exists() else None,
                   "pdf_base64": base64.b64encode(Path(pdf).read_bytes()).decode() if pdf and Path(pdf).exists() else None}
        try:
            r = net.session().post(os.environ["SHEETS_WEBAPP_URL"], data=json.dumps(payload).encode(),
                                   headers={"Content-Type": "text/plain;charset=utf-8"}, timeout=120)
            if '"emailed":true' not in r.text.replace(" ", ""):
                raise RuntimeError(r.text[:200])
            _mark(key)
            log("[email] sent via Apps Script")
            return "sent"
        except Exception as e:
            log(f"[email] FAILED (Apps Script): {e}")
            return f"failed: {e}"
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"], msg["To"] = os.environ["SMTP_USER"], os.environ["EMAIL_TO"]
    msg.set_content(f"Brand Intelligence · {kind_ar} · {rep['label']}\n{len(rep['rows'])} خبر. {report_url(rep) or ''}")
    msg.add_alternative(email_html(rep), subtype="html")
    for p in (rep.get("pdf"),):
        if p and Path(p).exists():
            msg.add_attachment(Path(p).read_bytes(), maintype="application", subtype="pdf", filename=Path(p).name)
    try:
        host, port = os.getenv("SMTP_HOST", "smtp.gmail.com"), int(os.getenv("SMTP_PORT", "465"))
        with smtplib.SMTP_SSL(host, port, timeout=60) as s:
            s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            s.send_message(msg)
        _mark(key)
        log("[email] sent")
        return "sent"
    except Exception as e:
        log(f"[email] FAILED: {e}")
        return f"failed: {e}"


CHAT_FILE = ROOT / "Configuration" / "telegram_chat.json"


def chat_id(log=print):
    """TELEGRAM_CHAT_ID secret, else saved file, else auto-detect from the last message sent to the bot."""
    if os.getenv("TELEGRAM_CHAT_ID"):
        return os.environ["TELEGRAM_CHAT_ID"]
    if CHAT_FILE.exists():
        return json.loads(CHAT_FILE.read_text())["chat_id"]
    try:
        r = net.session().get(f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN'].strip()}/getUpdates", timeout=30).json()
        if not r.get("ok"):
            log(f"[telegram] getUpdates refused: {r.get('error_code')} {r.get('description')} (check the token secret)")
        res = r.get("result", [])
        log(f"[telegram] getUpdates ok={r.get('ok')} updates={len(res)} kinds={sorted({k for u in res for k in u if k != 'update_id'})}")
        chats = [u[k]["chat"]["id"] for u in res for k in ("message", "edited_message", "my_chat_member", "channel_post") if k in u]
        if chats:
            CHAT_FILE.write_text(json.dumps({"chat_id": str(chats[-1])}))
            log(f"[telegram] chat id auto-detected and saved")
            return str(chats[-1])
    except Exception as e:
        log(f"[telegram] chat id detection failed: {type(e).__name__}: {e}"[:300])
    log("[telegram] no chat id yet: send any message to your bot, then it will be detected next run")
    return None


def _tg(method, data=None, files=None):
    tok = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    r = net.session().post(f"https://api.telegram.org/bot{tok}/{method}", data=data, files=files, timeout=60)
    if not r.json().get("ok"):
        raise RuntimeError(r.text[:200])


def telegram_text(rep):
    rows, url = rep["rows"], report_url(rep)
    t = [f"<b>Brand Intelligence · {E(rep['label'])}</b>",
         f"{len(rows)} خبر مهم · {len(rep['high'])} أولوية عالية · {rep['collected']} خبر اتجمعوا", ""]
    for i, n in enumerate(rows[:5], 1):
        t.append(f"{i}. <a href=\"{E(n['url'])}\">{E(_h(n)[:140])}</a>\n   <i>{E(n['source_name'])} · {n['overall_score']}/100</i>")
    if rep["mena"]:
        m = rep["mena"][0]
        t += ["", f"🌍 إقليمي: <a href=\"{E(m['url'])}\">{E(_h(m)[:140])}</a>"]
    if rep["tools"]:
        m = rep["tools"][0]
        t += [f"🛠 أدوات / AI: <a href=\"{E(m['url'])}\">{E(_h(m)[:140])}</a>"]
    if url:
        t += ["", f"📄 <a href=\"{url}\">التقرير الكامل</a> · والـ PDF جاي في الرسالة الجاية"]
    return "\n".join(t)


def send_telegram(rep, log=print):
    cfg = settings()["notifications"]
    key = f"telegram:{rep['fname']}"
    if not cfg["telegram_enabled"] or not os.getenv("TELEGRAM_BOT_TOKEN"):
        log("[telegram] skipped: TELEGRAM_BOT_TOKEN not set")
        return "skipped"
    if _sent().get(key):
        log("[telegram] already sent — no duplicate")
        return "duplicate-prevented"
    chat = chat_id(log)
    if not chat:
        return "skipped-no-chat"
    try:
        text = telegram_text(rep)
        if rep.get("png") and Path(rep["png"]).exists():
            with open(rep["png"], "rb") as f:
                _tg("sendPhoto", {"chat_id": chat, "caption": f"النشرة · {rep['label']}"}, {"photo": f})
        _tg("sendMessage", {"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true"})
        if rep.get("pdf") and Path(rep["pdf"]).exists():
            with open(rep["pdf"], "rb") as f:
                _tg("sendDocument", {"chat_id": chat}, {"document": f})
        _mark(key)
        log("[telegram] sent")
        return "sent"
    except Exception as e:
        log(f"[telegram] FAILED: {e}")
        return f"failed: {e}"


def critical_alerts(records, log=print):
    cfg = settings()["notifications"]
    if not (cfg["telegram_enabled"] and os.getenv("TELEGRAM_BOT_TOKEN")):
        return 0
    chat = chat_id(log)
    if not chat:
        return 0
    n = 0
    for r in records:
        if int(r.get("overall_score") or 0) >= cfg["critical_alert_score"] and r.get("date_status") == "fresh" \
                and not r.get("duplicate_of") and not _sent().get("alert:" + r["news_id"]):
            try:
                _tg("sendMessage", {"chat_id": chat, "parse_mode": "HTML",
                                    "text": f"🚨 <b>خبر مؤثر جداً:</b> <a href=\"{E(r['url'])}\">{E(_h(r))}</a>\n{E(r['source_name'])} · {r['overall_score']}/100"})
                _mark("alert:" + r["news_id"])
                n += 1
            except Exception as e:
                log(f"[alert] failed: {e}")
    return n
