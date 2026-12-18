import os
import threading
import pandas as pd
from flask import Flask, render_template, jsonify, request, send_file

from peer_runner import PGSSession

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CAPTCHA_IMG = os.path.join(BASE_DIR, "captcha_preview.png")

FARMER_SHEET_ID = "1yWMzFll5UeVKLUfr52r5Qb1hXBBVsKiCAyXOabbsz1k"
FARMER_SHEET_GID = "1700506231"
FARMER_SHEET_URL = f"https://docs.google.com/spreadsheets/d/{FARMER_SHEET_ID}/edit?gid={FARMER_SHEET_GID}#gid={FARMER_SHEET_GID}"
FARMER_CSV_URL = f"https://docs.google.com/spreadsheets/d/{FARMER_SHEET_ID}/export?format=csv&gid={FARMER_SHEET_GID}"

MEMBER_SHEET_ID = "1dXKblaVm_HKjJO4RC6evCJ0bZqiKj-ewQEe5nWBqhJA"
MEMBER_SHEET_GID = "1788937866"
MEMBER_SHEET_URL = f"https://docs.google.com/spreadsheets/d/{MEMBER_SHEET_ID}/edit?gid={MEMBER_SHEET_GID}#gid={MEMBER_SHEET_GID}"
MEMBER_CSV_URL = f"https://docs.google.com/spreadsheets/d/{MEMBER_SHEET_ID}/export?format=csv&gid={MEMBER_SHEET_GID}"

session = PGSSession()
JOB_STATUS = {"running": False, "logs": []}


@app.route("/")
def home():
    return render_template(
        "index.html",
        farmer_sheet_url=FARMER_SHEET_URL,
        member_sheet_url=MEMBER_SHEET_URL
    )


@app.route("/load-login", methods=["POST"])
def load_login():
    try:
        session.start_and_get_captcha(CAPTCHA_IMG)
        return jsonify({"status": "ok", "message": "Login page loaded. CAPTCHA dekhkar submit karein."})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/captcha-img")
def captcha_img():
    if os.path.exists(CAPTCHA_IMG):
        return send_file(CAPTCHA_IMG, mimetype="image/png")
    return "No image", 404


@app.route("/status")
def status():
    return jsonify(JOB_STATUS)


@app.route("/login-and-start", methods=["POST"])
def login_and_start():
    if JOB_STATUS["running"]:
        return jsonify({"status": "busy", "message": "Automation pehle se chal raha hai."}), 409

    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = (data.get("password") or "").strip()
    captcha = (data.get("captcha") or "").strip()

    if not username or not password or not captcha:
        return jsonify({"status": "error", "message": "Username, Password aur CAPTCHA teeno bharein."}), 400

    JOB_STATUS["running"] = True
    JOB_STATUS["logs"] = ["Submitting login to PGS portal..."]

    def log_fn(msg):
        JOB_STATUS["logs"].append(str(msg))
        print(msg, flush=True)

    def worker():
        try:
            session.submit_login(username, password, captcha)
            log_fn("Login submitted. Starting Google Sheet automation...")
            session.run_automation(MEMBER_CSV_URL, FARMER_CSV_URL, log=log_fn)
            log_fn("✓ ALL DONE!")
        except Exception as e:
            log_fn(f"✗ ERROR: {e}")
        finally:
            session.close()
            JOB_STATUS["running"] = False

    threading.Thread(target=worker, daemon=True).start()
    return jsonify({"status": "started", "message": "Login & Automation start ho gaya!"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
