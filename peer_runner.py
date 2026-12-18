import time
from decimal import Decimal, InvalidOperation
import pandas as pd
from playwright.sync_api import sync_playwright

LOGIN_URL = "https://pgsindia-ncof.gov.in/NF/"
ADD_PEER_URL = "https://pgsindia-ncof.gov.in/NF/farmer/peer/add"
PAGE_TIMEOUT = 45000
DROPDOWN_TIMEOUT = 25000

YEAR = "2026"
SEASON = "Kharif"
MONTH = "October"
FROM_DATE = "10/04/2026"
TO_DATE = "10/10/2026"


class PGSSession:
    """Ek hi Playwright browser session ko login se automation tak zinda rakhta hai."""
    def __init__(self):
        self.pw = None
        self.browser = None
        self.context = None
        self.page = None

    def start_and_get_captcha(self, captcha_path):
        self.close()
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"]
        )
        self.context = self.browser.new_context(
            viewport={"width": 1366, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="en-IN"
        )
        self.page = self.context.new_page()
        self.page.set_default_timeout(PAGE_TIMEOUT)
        self.page.on("dialog", lambda d: d.accept())

        self.page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT)
        self.page.wait_for_timeout(1500)

        # Login form ka screenshot (jisme CAPTCHA dikhega)
        self.page.screenshot(path=captcha_path, full_page=False)

    def submit_login(self, username, password, captcha):
        page = self.page
        if not page:
            raise RuntimeError("Pehle 'Load Login & CAPTCHA' par click karein.")

        # Login inputs (website ke hisaab se adjust kar sakte hain)
        page.locator(
            'input[type="text"], input[name*="user" i], input[id*="user" i]'
        ).first.fill(username)
        page.locator('input[type="password"]').first.fill(password)

        # CAPTCHA input box
        captcha_input = page.locator(
            'input[name*="captcha" i], input[id*="captcha" i]'
        ).first
        captcha_input.fill(captcha)

        # Login / Submit button click
        page.locator(
            'button[type="submit"], input[type="submit"], '
            'button:has-text("Login"), button:has-text("Sign In")'
        ).first.click()
        page.wait_for_timeout(3000)

    def run_automation(self, peer_csv, farmer_csv, log=print):
        page = self.page
        if not page:
            raise RuntimeError("Active login session nahi mila.")

        peer_df = pd.read_csv(peer_csv, dtype=str, keep_default_na=False, encoding="utf-8-sig")
        peer_df.columns = peer_df.columns.str.strip()

        farmer_df = pd.read_csv(farmer_csv, dtype=str, keep_default_na=False, encoding="utf-8-sig")
        farmer_df.columns = farmer_df.columns.str.strip()

        if len(peer_df) == 0 or len(farmer_df) == 0:
            raise ValueError("Google Sheet mein data khali hai.")

        peer_row = peer_df.iloc[0]
        members = [
            _clean(peer_row["member1"]),
            _clean(peer_row["member2"]),
            _clean(peer_row["member3"])
        ]

        log("Opening Peer Appraisal page...")
        page.goto(ADD_PEER_URL, wait_until="commit", timeout=PAGE_TIMEOUT)
        page.locator("#multiselect").wait_for(state="visible", timeout=PAGE_TIMEOUT)
        log("✓ Page loaded (Login successful).")

        _select_dropdown(page, "#financialYearMasterId", YEAR, 500, log)
        _select_dropdown(page, "#season", SEASON, 500, log)
        _select_dropdown(page, "#month", MONTH, 500, log)
        _fill_input(page, "#peerAppraisalFromDateStr", FROM_DATE, log)
        _fill_input(page, "#peerAppraisalToDateStr", TO_DATE, log)

        # Select 3 Peers
        target = page.locator("#multiselect_to").first
        if target.locator("option").count() > 0:
            page.locator("#multiselect_leftAll").click()
            page.wait_for_timeout(500)

        source = page.locator("#multiselect").first
        for member in members:
            matched_value = None
            options = source.locator("option")
            for i in range(options.count()):
                opt = options.nth(i)
                if _norm(opt.inner_text()) == _norm(member):
                    matched_value = opt.get_attribute("value") or ""
                    break
            if matched_value is None:
                raise RuntimeError(f"Peer member not found: {member}")
            source.select_option(value=matched_value)
            page.locator("#multiselect_rightSelected").click()
            page.wait_for_timeout(400)
            log(f"✓ Peer selected: {member}")

        # Process Farmer Rows
        for idx, row in farmer_df.iterrows():
            rnum = idx + 2
            farmer = _clean(row["Farmer"])
            category = _clean(row["Category"])
            crop = _clean(row["Crop"])
            area = _clean_number(row["Area"])
            exp_yield = _clean_number(row["Yield"])
            self_cons = _clean_number(row["Self Consumption"])

            log(f"--- Row {rnum}: {farmer} ({crop}) ---")
            _select_dropdown(page, "#fmrExpYields", farmer, 1200, log)
            _select_dropdown(page, "#cgName", category, 1000, log)
            _select_dropdown(page, "#cropName", crop, 500, log)
            _fill_input(page, "#areaShowInHa", area, log)
            _fill_input(page, "#expQuintals", exp_yield, log)
            _fill_input(page, "#selfQuintals", self_cons, log)

            before = page.locator("#addFarmerYieldsRow tr").count()
            page.locator("button.addfarmerYieldsBtn").first.click()
            deadline = time.time() + 10
            while time.time() < deadline:
                if page.locator("#addFarmerYieldsRow tr").count() > before:
                    break
                page.wait_for_timeout(300)
            log(f"✓ Row {rnum} added.")

        page.wait_for_timeout(1500)
        save_btn = page.locator("#submitBtnNext1").first
        save_btn.wait_for(state="visible", timeout=PAGE_TIMEOUT)
        save_btn.click()
        page.wait_for_timeout(3000)
        log("✓ Save & Next clicked.")

    def close(self):
        try:
            if self.browser:
                self.browser.close()
            if self.pw:
                self.pw.stop()
        except Exception:
            pass
        self.pw = self.browser = self.context = self.page = None


def _clean(v):
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except Exception:
        pass
    return " ".join(str(v).strip().split())


def _norm(v):
    return " ".join(_clean(v).upper().split())


def _clean_number(v):
    v = _clean(v)
    if not v:
        return ""
    try:
        n = Decimal(v)
        return str(int(n)) if n == n.to_integral() else format(n.normalize(), "f")
    except Exception:
        return v


def _select_dropdown(page, selector, value, wait_after=700, log=print):
    value = _clean(value)
    dropdown = page.locator(selector).first
    dropdown.wait_for(state="visible", timeout=PAGE_TIMEOUT)

    deadline = time.time() + DROPDOWN_TIMEOUT / 1000
    matched_value, matched_label = None, None
    while time.time() < deadline:
        options = dropdown.locator("option")
        for i in range(options.count()):
            opt = options.nth(i)
            label = _clean(opt.inner_text())
            if _norm(label) == _norm(value):
                matched_value = opt.get_attribute("value") or ""
                matched_label = label
                break
        if matched_value is not None:
            break
        page.wait_for_timeout(300)

    if matched_value is None:
        raise RuntimeError(f"Option '{value}' not found in {selector}")

    dropdown.select_option(value=matched_value)
    dropdown.dispatch_event("change")
    page.wait_for_timeout(wait_after)
    log(f"✓ {selector} = {matched_label}")


def _fill_input(page, selector, value, log=print):
    field = page.locator(selector).first
    field.wait_for(state="visible", timeout=PAGE_TIMEOUT)
    field.fill(_clean(value))
    field.dispatch_event("input")
    field.dispatch_event("change")
    field.dispatch_event("blur")
    log(f"✓ {selector} = {value}")
