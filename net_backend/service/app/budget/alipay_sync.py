"""支付宝账单邮件同步（IMAP）。"""

from __future__ import annotations

import email
import imaplib
import re
from datetime import datetime, timedelta
from email.header import decode_header
from typing import Any, Dict, List, Optional, Tuple

from app.budget.constants import MERCHANT_CATEGORY_RULES, PLATFORM_ALIPAY, SOURCE_AUTO, TRADE_TYPE_EXPENSE, TRADE_TYPE_INCOME


def _decode_mime(s: str) -> str:
    if not s:
        return ""
    parts = decode_header(s)
    out: List[str] = []
    for part, enc in parts:
        if isinstance(part, bytes):
            out.append(part.decode(enc or "utf-8", errors="replace"))
        else:
            out.append(str(part))
    return "".join(out)


def _extract_body(msg: email.message.Message) -> str:
    texts: List[str] = []
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            if ctype in ("text/plain", "text/html"):
                payload = part.get_payload(decode=True)
                if payload:
                    texts.append(payload.decode(part.get_content_charset() or "utf-8", errors="replace"))
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            texts.append(payload.decode(msg.get_content_charset() or "utf-8", errors="replace"))
    return "\n".join(texts)


def _rule_category(merchant: str, remark: str, history: Dict[str, str]) -> str:
    if merchant in history:
        return history[merchant]
    text = f"{merchant} {remark}"
    for keyword, cat in MERCHANT_CATEGORY_RULES:
        if keyword in text:
            return cat
    return "购物"


def _parse_amount(text: str) -> Optional[int]:
    """解析金额为分。"""
    patterns = [
        r"(?:金额|收入|支出|付款)[：:]\s*¥?\s*([\d,]+\.?\d*)",
        r"¥\s*([\d,]+\.?\d*)",
        r"([\d,]+\.\d{2})\s*元",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            try:
                yuan = float(m.group(1).replace(",", ""))
                return int(round(yuan * 100))
            except ValueError:
                continue
    return None


def _parse_trade_time(text: str, fallback: datetime) -> str:
    patterns = [
        r"(?:交易时间|付款时间|创建时间)[：:]\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}[日\s]+\d{1,2}:\d{2}(?::\d{2})?)",
        r"(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})",
        r"(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            raw = m.group(1)
            raw = raw.replace("年", "-").replace("月", "-").replace("日", " ").replace("/", "-")
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
                try:
                    return datetime.strptime(raw.strip(), fmt).isoformat(sep=" ", timespec="seconds")
                except ValueError:
                    continue
    return fallback.isoformat(sep=" ", timespec="seconds")


def _parse_merchant(text: str) -> str:
    patterns = [
        r"(?:交易对方|对方账户|商户名称|收款方)[：:]\s*([^\n\r<]+)",
        r"(?:商品说明|商品名称)[：:]\s*([^\n\r<]+)",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.group(1).strip()[:80]
    return ""


def _parse_trade_no(text: str, msg_id: str) -> str:
    patterns = [
        r"(?:交易号|订单号|流水号)[：:]\s*([A-Za-z0-9]+)",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.group(1).strip()
    return f"alipay_{msg_id}"


def _parse_type(text: str) -> str:
    if re.search(r"收入|收款|到账", text) and not re.search(r"支出|付款|消费", text):
        return TRADE_TYPE_INCOME
    return TRADE_TYPE_EXPENSE


def parse_alipay_email_body(body: str, msg_id: str, received: datetime, history: Dict[str, str]) -> Optional[Dict[str, Any]]:
    if not body or "支付宝" not in body and "alipay" not in body.lower():
        # 仍尝试解析，部分邮件正文不含关键字
        pass
    amount = _parse_amount(body)
    if amount is None or amount <= 0:
        return None
    merchant = _parse_merchant(body)
    remark = ""
    m = re.search(r"(?:商品说明|备注)[：:]\s*([^\n\r<]+)", body)
    if m:
        remark = m.group(1).strip()[:200]
    trade_type = _parse_type(body)
    trade_time = _parse_trade_time(body, received)
    trade_no = _parse_trade_no(body, msg_id)
    category = _rule_category(merchant, remark, history)
    return {
        "trade_time": trade_time,
        "type": trade_type,
        "amount": amount,
        "category": category,
        "merchant": merchant,
        "remark": remark,
        "trade_no": trade_no,
        "platform": PLATFORM_ALIPAY,
        "source": SOURCE_AUTO,
        "ai_category": category,
        "manual_category": "",
    }


def _imap_server_for_email(addr: str) -> Tuple[str, int]:
    domain = addr.split("@")[-1].lower()
    mapping = {
        "qq.com": ("imap.qq.com", 993),
        "foxmail.com": ("imap.qq.com", 993),
        "163.com": ("imap.163.com", 993),
        "126.com": ("imap.126.com", 993),
        "yeah.net": ("imap.yeah.net", 993),
        "gmail.com": ("imap.gmail.com", 993),
        "outlook.com": ("imap-mail.outlook.com", 993),
    }
    return mapping.get(domain, ("imap." + domain, 993))


def sync_alipay_from_imap(
    email_addr: str,
    auth_code: str,
    history: Dict[str, str],
    days_back: int = 7,
) -> Tuple[List[Dict[str, Any]], str]:
    if not email_addr or not auth_code:
        return [], "未配置支付宝邮箱或授权码"
    host, port = _imap_server_for_email(email_addr)
    since = (datetime.now() - timedelta(days=max(1, days_back))).strftime("%d-%b-%Y")
    parsed: List[Dict[str, Any]] = []
    try:
        mail = imaplib.IMAP4_SSL(host, port)
        mail.login(email_addr, auth_code)
        mail.select("INBOX")
        # 搜索支付宝相关邮件
        queries = [
            f'(SINCE "{since}" SUBJECT "支付宝")',
            f'(SINCE "{since}" FROM "alipay")',
            f'(SINCE "{since}" BODY "支付宝")',
        ]
        all_ids: List[bytes] = []
        for q in queries:
            try:
                _, data = mail.search(None, q)
                if data and data[0]:
                    all_ids.extend(data[0].split())
            except imaplib.IMAP4.error:
                continue
        seen = set()
        for num in all_ids:
            if num in seen:
                continue
            seen.add(num)
            _, msg_data = mail.fetch(num, "(RFC822)")
            if not msg_data or not msg_data[0]:
                continue
            raw = msg_data[0][1]
            msg = email.message_from_bytes(raw)
            subject = _decode_mime(msg.get("Subject", ""))
            body = _extract_body(msg)
            full_text = f"{subject}\n{body}"
            received = datetime.now()
            try:
                date_hdr = msg.get("Date")
                if date_hdr:
                    received = email.utils.parsedate_to_datetime(date_hdr).replace(tzinfo=None)
            except Exception:
                pass
            item = parse_alipay_email_body(full_text, num.decode(), received, history)
            if item:
                parsed.append(item)
        mail.logout()
        return parsed, f"扫描 {len(seen)} 封邮件，解析 {len(parsed)} 条交易"
    except imaplib.IMAP4.error as e:
        return [], f"IMAP 登录失败：{e}"
    except Exception as e:
        return [], f"同步异常：{e}"
