import os
import threading
import pandas as pd
from flask import Flask, render_template, redirect, jsonify, request

from peer_runner import run_peer_automation

app = Flask(__name__)

# ============================================================
# DONO GOOGLE SHEETS LINKS & DIRECT CSV EXPORT URLS
# ============================================================
FARMER_SHEET_ID = "1yWMzFll5UeVKLUfr52r5Qb1hXBBVsKiCAyXOabbsz1k"
FARMER_SHEET_GID = "1700506231"
FARMER_SHEET_URL = (
    f"https://docs.google.com/spreadsheets/d/{FARMER_SHEET_ID}"
    f"/edit?gid={FARMER_SHEET_GID}#gid={FARMER_SHEET_GID}"
)
FARMER_CSV_URL = (
    f"https://docs.google.com/spreadsheets/d/{FARMER_SHEET_ID}"
    f"/export?format=csv&gid={FARMER_SHEET_GID}"
)

MEMBER_SHEET_ID = "1dXKblaVm_HKjJO4RC6evCJ0bZqiKj-ewQEe5nWBqhJA"
MEMBER_SHEET_GID = "1788937866"
MEMBER_SHEET_URL = (
    f"https://docs.google.com/spreadsheets/d/{MEMBER_SHEET_ID}"
    f"/edit?gid={MEMBER_SHEET_GID}#gid={MEMBER_SHEET_GID}"
)
MEMBER_CSV_URL = (
    f"https://docs.google.com/spreadsheets/d/{MEMBER_SHEET_ID}"
    f"/export?format=csv&gid={MEMBER_SHEET_GID}"
)

PGS_URL = "https://pgsindia-ncof.gov.in/NF/"

JOB_STATUS = {"running": False, "logs": []}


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

    # Test reading both Google Sheets as CSV directly
    try:
        farmer_count = len(pd.read_csv(FARMER_CSV_URL, dtype=str, keep_default_na=False))
        member_count = len(pd.read_csv(MEMBER_CSV_URL, dtype=str, keep_default_na=False))
    except Exception as e:
        return jsonify({
            "status": "error",
            "message": f"Google Sheet CSV read error (Share -> 'Anyone with the link' check karein): {e}"
        }), 500

    JOB_STATUS["running"] = True
    JOB_STATUS["logs"] = [f"Loaded from Google Sheets: {farmer_count} farmers, {member_count} member rows."]

    def log_fn(msg):
        JOB_STATUS["logs"].append(str(msg))
        print(msg, flush=True)

    def worker():
        try:
            # Direct Google Sheet CSV URLs pass ho rahe hain
            run_peer_automation(
                peer_csv=MEMBER_CSV_URL,
                farmer_csv=FARMER_CSV_URL,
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
        "message": f"Google Sheets loaded ({farmer_count} farmers). Automation start ho gaya!"
    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
