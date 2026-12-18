import json
import os
import threading
import gspread
import pandas as pd
from flask import Flask, render_template, redirect, jsonify, request
from google.oauth2.service_account import Credentials

from peer_runner import run_peer_automation

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CREDENTIALS_FILE = os.path.join(BASE_DIR, "credentials.json")

# ============================================================
# GOOGLE SHEETS CONFIG (Dono alag sheets ke links & IDs)
# ============================================================
FARMER_SHEET_ID = "1yWMzFll5UeVKLUfr52r5Qb1hXBBVsKiCAyXOabbsz1k"
FARMER_SHEET_GID = 1700506231
FARMER_SHEET_URL = (
    f"https://docs.google.com/spreadsheets/d/{FARMER_SHEET_ID}"
    f"/edit?gid={FARMER_SHEET_GID}#gid={FARMER_SHEET_GID}"
)

MEMBER_SHEET_ID = "1dXKblaVm_HKjJO4RC6evCJ0bZqiKj-ewQEe5nWBqhJA"
MEMBER_SHEET_GID = 1788937866
MEMBER_SHEET_URL = (
    f"https://docs.google.com/spreadsheets/d/{MEMBER_SHEET_ID}"
    f"/edit?gid={MEMBER_SHEET_GID}#gid={MEMBER_SHEET_GID}"
)

PGS_URL = "https://pgsindia-ncof.gov.in/NF/"
FARMER_CSV = os.path.join(BASE_DIR, "farmer_yields.csv")
PEER_CSV = os.path.join(BASE_DIR, "peer_members.csv")

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

JOB_STATUS = {"running": False, "logs": []}


def get_gspread_client():
    creds_json = os.environ.get("GOOGLE_CREDENTIALS_JSON")
    if creds_json:
        info = json.loads(creds_json)
        creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    else:
        creds = Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=SCOPES)
    return gspread.authorize(creds)


def sync_sheets_to_csv():
    gc = get_gspread_client()

    # 1. Farmer Sheet sync (by exact gid)
    farmer_sh = gc.open_by_key(FARMER_SHEET_ID)
    farmer_ws = farmer_sh.get_worksheet_by_id(FARMER_SHEET_GID)
    farmers_data = farmer_ws.get_all_records()
    pd.DataFrame(farmers_data).to_csv(FARMER_CSV, index=False, encoding="utf-8")

    # 2. Member Sheet sync (by exact gid)
    member_sh = gc.open_by_key(MEMBER_SHEET_ID)
    member_ws = member_sh.get_worksheet_by_id(MEMBER_SHEET_GID)
    members_data = member_ws.get_all_records()
    pd.DataFrame(members_data).to_csv(PEER_CSV, index=False, encoding="utf-8")

    return len(farmers_data), len(members_data)


@app.route("/")
def home():
    return render_template(
        "index.html",
        farmer_sheet_url=FARMER_SHEET_URL,
        member_sheet_url=MEMBER_SHEET_URL,
        pgs_url=PGS_URL
    )


@app.route("/open-farmers")
def open_farmers():
    return redirect(FARMER_SHEET_URL)


@app.route("/open-members")
def open_members():
    return redirect(MEMBER_SHEET_URL)


@app.route("/status")
def status():
    return jsonify(JOB_STATUS)


@app.route("/run-pgs", methods=["POST"])
def run_pgs():
    if JOB_STATUS["running"]:
        return jsonify({"status": "busy", "message": "Automation pehle se chal raha hai."}), 409

    data = request.get_json(silent=True) or {}
    cookie_header = (data.get("cookie") or "").strip()
    if not cookie_header:
        return jsonify({"status": "error", "message": "Please PGS Session Cookie paste karein."}), 400

    try:
        farmer_count, member_count = sync_sheets_to_csv()
    except Exception as e:
        return jsonify({"status": "error", "message": f"Google Sheet sync error: {e}"}), 500

    JOB_STATUS["running"] = True
    JOB_STATUS["logs"] = [f"Synced: {farmer_count} farmers, {member_count} member rows."]

    def log_fn(msg):
        JOB_STATUS["logs"].append(str(msg))
        print(msg, flush=True)

    def worker():
        try:
            run_peer_automation(
                peer_csv=PEER_CSV,
                farmer_csv=FARMER_CSV,
                cookie_header=cookie_header,
                log=log_fn
            )
            log_fn("✓ ALL DONE!")
        except Exception as e:
            log_fn(f"✗ ERROR: {e}")
        finally:
            JOB_STATUS["running"] = False

    threading.Thread(target=worker, daemon=True).start()

    return jsonify({
        "status": "started",
        "message": f"Sync complete ({farmer_count} farmers). Background automation start ho gaya!"
    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
