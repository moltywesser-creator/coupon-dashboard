import json
import os
import re
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from dateutil import parser as date_parser
from flask import Flask, jsonify, redirect, render_template, request, url_for

BASE_DIR = Path(__file__).resolve().parent
CACHE_PATH = BASE_DIR / "data" / "cache.json"
ENV_PATH = Path.home() / ".openclaw" / ".env"
BOOTSTRAP_PASSWORD = "moltypass"
REFRESH_INTERVAL_SECONDS = 5 * 60

app = Flask(__name__, template_folder="templates", static_folder="static")


def load_env_vars() -> dict:
    env = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text().splitlines():
            if not line.strip() or line.strip().startswith("#"):
                continue
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    env.setdefault("GOG_KEYRING_PASSWORD", BOOTSTRAP_PASSWORD)
    return {**os.environ, **env}


def run_gog(args: list[str]) -> dict:
    command = ["gog", "gmail"] + args
    env = load_env_vars()
    proc = subprocess.run(
        command,
        capture_output=True,
        text=True,
        env=env,
        timeout=40,
    )
    if proc.returncode != 0:
        app.logger.warning("gog command failed: %s", proc.stderr.strip())
        raise RuntimeError(f"gog command failed: {proc.stderr.strip()}" if proc.stderr else "gog error")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        app.logger.warning("gog output not JSON: %s", proc.stdout)
        raise


def fetch_threads(limit=6) -> list[dict]:
    query = "subject:(gutschein OR Gutschein OR Angebot)"
    payload = run_gog(["search", query, "--max", str(limit), "--json"])
    return payload.get("threads", [])


def fetch_message(thread_id: str) -> dict:
    return run_gog(["get", thread_id, "--format", "full", "--json"])


def parse_text_from_message(payload: dict) -> str:
    body = payload.get("body")
    if body:
        return body.strip()

    for part in payload.get("message", {}).get("payload", {}).get("parts", []):
        if part.get("mimeType") == "text/plain":
            data = part.get("body", {}).get("data")
            if data:
                return data.replace("\n", " ").strip()
    return ""


def parse_coupon(text: str, thread_info: dict) -> dict | None:
    if not text:
        return None

    code_match = re.search(r"\b([A-Z0-9]{2,}-[A-Z0-9]{2,}-[A-Z0-9]{2,})\b", text)
    if not code_match:
        code_match = re.search(r"\b([A-Z0-9]{6,})\b", text)
    code = code_match.group(1) if code_match else ""

    discount = ""
    discount_match = re.search(r"(\d+[.,]?\d*)\s*(€|EUR)\s*(?:Rabatt|Gutschein|Abzug|Preis)", text)
    if discount_match:
        discount = f"{discount_match.group(1).replace(',', '.')}€"

    min_order = None
    min_match = re.search(r"Mindestbestellwert[^\d]*(\d+[.,]?\d*)\s*€", text)
    if min_match:
        min_order = float(min_match.group(1).replace(".", "").replace(",", "."))

    expiry = None
    expiry_match = re.search(r"(gilt|gültig)\s*(für|bis)?\s*(\d+)\s*(Tage|Wochen|Monat)\b", text, re.IGNORECASE)
    thread_date = thread_info.get("date")
    try:
        thread_dt = date_parser.parse(thread_date) if thread_date else datetime.utcnow()
    except (ValueError, TypeError):
        thread_dt = datetime.utcnow()

    if expiry_match:
        amount = int(expiry_match.group(3))
        unit = expiry_match.group(4).lower()
        if "tag" in unit:
            expiry = thread_dt + timedelta(days=amount)
        elif "wochen" in unit:
            expiry = thread_dt + timedelta(weeks=amount)
        else:
            expiry = thread_dt + timedelta(days=amount * 30)
    else:
        expiry = thread_dt + timedelta(weeks=4)

    restrictions = ""
    restriction_match = re.search(r"Ausgenommen:(.*?)(?:\.|$)", text, re.IGNORECASE)
    if restriction_match:
        restrictions = restriction_match.group(1).strip()
    else:
        restrictions = "Keine weiteren Hinweise"

    notes = " ".join(text.split("\n")[:3])
    store = "Sonstige"
    for store_name in ("Netto", "Lidl", "Aldi", "Aldi Süd", "Kaufland"):
        if re.search(store_name, text, re.IGNORECASE):
            store = store_name
            break

    return {
        "thread_id": thread_info.get("id"),
        "code": code,
        "discount": discount,
        "min_order": min_order,
        "expires_on": expiry.date().isoformat() if expiry else None,
        "restrictions": restrictions,
        "notes": notes,
        "status": "new",
        "subject": thread_info.get("subject", "Newsletter"),
        "created_at": thread_dt.isoformat(),
        "store": store,
        "source": thread_info.get("from"),
    }


def load_cache() -> dict:
    if not CACHE_PATH.exists():
        CACHE_PATH.parent.mkdir(exist_ok=True)
        CACHE_PATH.write_text(json.dumps({"last_fetch": None, "coupons": []}, indent=2), encoding="utf-8")
    return json.loads(CACHE_PATH.read_text(encoding="utf-8"))


def save_cache(cache: dict) -> None:
    CACHE_PATH.parent.mkdir(exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")


def needs_refresh(cache: dict) -> bool:
    last = cache.get("last_fetch")
    if not last:
        return True
    try:
        last_dt = date_parser.parse(last)
    except (ValueError, TypeError):
        return True
    return (datetime.utcnow() - last_dt).total_seconds() > REFRESH_INTERVAL_SECONDS


def refresh_cache(cache: dict) -> dict:
    try:
        threads = fetch_threads()
    except RuntimeError:
        return cache

    existing = {entry["thread_id"]: entry for entry in cache.get("coupons", [])}
    updated = existing.copy()

    for thread in threads:
        try:
            message = fetch_message(thread["id"])
        except RuntimeError:
            continue
        parsed = parse_coupon(parse_text_from_message(message), thread)
        if not parsed:
            continue
        existing_entry = updated.get(parsed["thread_id"])
        if existing_entry:
            parsed["status"] = existing_entry.get("status", "new")
        updated[parsed["thread_id"]] = parsed

    cache["coupons"] = sorted(
        updated.values(), key=lambda item: item.get("created_at", ""), reverse=True
    )
    cache["last_fetch"] = datetime.utcnow().isoformat()
    save_cache(cache)
    return cache


def get_coupons(refresh: bool = False) -> dict:
    cache = load_cache()
    if refresh or needs_refresh(cache):
        cache = refresh_cache(cache)
    return cache


def toggle_coupon_status(code: str) -> bool:
    cache = load_cache()
    updated = False
    for entry in cache.get("coupons", []):
        if entry.get("code") == code:
            entry["status"] = "used" if entry.get("status") == "new" else "new"
            updated = True
            break
    if updated:
        save_cache(cache)
    return updated


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/api/coupons")
def api_coupons():
    refresh = request.args.get("refresh") == "1"
    cache = get_coupons(refresh)
    return jsonify(
        {
            "coupons": cache.get("coupons", []),
            "last_fetch": cache.get("last_fetch"),
        }
    )


@app.route("/api/coupons/<code>/toggle", methods=["POST"])
def api_toggle(code: str):
    full_code = code.replace("%20", " ")
    if toggle_coupon_status(full_code):
        return jsonify({"success": True})
    return jsonify({"success": False}), 404


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
