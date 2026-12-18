import time
from decimal import Decimal, InvalidOperation
import pandas as pd
from playwright.sync_api import sync_playwright

ADD_PEER_URL = "https://pgsindia-ncof.gov.in/NF/farmer/peer/add"
PAGE_TIMEOUT = 45000
DROPDOWN_TIMEOUT = 25000

YEAR = "2026"
SEASON = "Kharif"
MONTH = "October"
FROM_DATE = "10/04/2026"
TO_DATE = "10/10/2026"


def clean_value(v):
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except Exception:
        pass
    return " ".join(str(v).strip().split())


def normalize(v):
    return " ".join(clean_value(v).upper().split())


def to_decimal(v, name):
    v = clean_value(v)
    if not v:
        raise ValueError(f"{name} is empty.")
    try:
        return Decimal(v)
    except (InvalidOperation, ValueError):
        raise ValueError(f"Invalid {name}: {v}")


def clean_number(v):
    v = clean_value(v)
    if not v:
        return ""
    try:
        n = Decimal(v)
        return str(int(n)) if n == n.to_integral() else format(n.normalize(), "f")
    except Exception:
        return v


def parse_cookies(cookie_header):
    """'JSESSIONID=abc; other=xyz' ko Playwright cookie list mein badalta hai."""
    cookies = []
    for part in cookie_header.split(";"):
        part = part.strip()
        if "=" in part:
            name, value = part.split("=", 1)
            cookies.append({
                "name": name.strip(),
                "value": value.strip(),
                "domain": "pgsindia-ncof.gov.in",
                "path": "/"
            })
    return cookies


def select_dropdown(page, selector, value, wait_after=700, log=print):
    value = clean_value(value)
    dropdown = page.locator(selector).first
    dropdown.wait_for(state="visible", timeout=PAGE_TIMEOUT)

    deadline = time.time() + DROPDOWN_TIMEOUT / 1000
    matched_value, matched_label = None, None
    while time.time() < deadline:
        options = dropdown.locator("option")
        for i in range(options.count()):
            opt = options.nth(i)
            label = clean_value(opt.inner_text())
            if normalize(label) == normalize(value):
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


def fill_input(page, selector, value, log=print):
    field = page.locator(selector).first
    field.wait_for(state="visible", timeout=PAGE_TIMEOUT)
    field.fill(clean_value(value))
    field.dispatch_event("input")
    field.dispatch_event("change")
    field.dispatch_event("blur")
    log(f"✓ {selector} = {value}")


def read_offered_area(page):
    field = page.locator("#actalOrganicAreaHa").first
    field.wait_for(state="visible", timeout=PAGE_TIMEOUT)

    deadline = time.time() + 12
    while time.time() < deadline:
        val = clean_value(field.input_value())
        if val:
            try:
                return Decimal(val)
            except Exception:
                pass
        page.wait_for_timeout(300)

    raise RuntimeError("Offered for Natural did not populate after farmer selection.")


def run_peer_automation(peer_csv, farmer_csv, cookie_header, log=print):
    peer_df = pd.read_csv(peer_csv, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    peer_df.columns = peer_df.columns.str.strip()

    farmer_df = pd.read_csv(farmer_csv, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    farmer_df.columns = farmer_df.columns.str.strip()

    if len(peer_df) == 0:
        raise ValueError("Member Google Sheet mein koi data nahi hai.")
    if len(farmer_df) == 0:
        raise ValueError("Farmer Google Sheet mein koi data nahi hai.")

    peer_row = peer_df.iloc[0]
    members = [
        clean_value(peer_row["member1"]),
        clean_value(peer_row["member2"]),
        clean_value(peer_row["member3"])
    ]

    cookies = parse_cookies(cookie_header)
    if not cookies:
        raise ValueError("Valid Session Cookie nahi mili.")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"]
        )
        context = browser.new_context(
            viewport={"width": 1366, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="en-IN"
        )
        context.add_cookies(cookies)
        page = context.new_page()
        page.set_default_timeout(PAGE_TIMEOUT)
        page.on("dialog", lambda d: d.accept())

        log("Opening Peer Appraisal page...")
        page.goto(ADD_PEER_URL, wait_until="commit", timeout=PAGE_TIMEOUT)
        page.locator("#multiselect").wait_for(state="visible", timeout=PAGE_TIMEOUT)
        log("✓ Page loaded (Session Cookie valid).")

        # Appraisal Details
        select_dropdown(page, "#financialYearMasterId", YEAR, 500, log)
        select_dropdown(page, "#season", SEASON, 500, log)
        select_dropdown(page, "#month", MONTH, 500, log)
        fill_input(page, "#peerAppraisalFromDateStr", FROM_DATE, log)
        fill_input(page, "#peerAppraisalToDateStr", TO_DATE, log)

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
                if normalize(opt.inner_text()) == normalize(member):
                    matched_value = opt.get_attribute("value") or ""
                    break
            if matched_value is None:
                raise RuntimeError(f"Peer member not found: {member}")
            source.select_option(value=matched_value)
            page.locator("#multiselect_rightSelected").click()
            page.wait_for_timeout(400)
            log(f"✓ Peer selected: {member}")

        # Process Farmers
        for idx, row in farmer_df.iterrows():
            rnum = idx + 2
            farmer = clean_value(row["Farmer"])
            category = clean_value(row["Category"])
            crop = clean_value(row["Crop"])
            area = clean_number(row["Area"])
            exp_yield = clean_number(row["Yield"])
            self_cons = clean_number(row["Self Consumption"])

            log(f"--- Row {rnum}: {farmer} ({crop}) ---")
            select_dropdown(page, "#fmrExpYields", farmer, 1200, log)

            offered_area = read_offered_area(page)
            requested_area = to_decimal(area, f"Area at row {rnum}")
            if requested_area > offered_area:
                raise ValueError(
                    f"CSV area {requested_area} HA > Offered {offered_area} HA for '{farmer}'."
                )

            select_dropdown(page, "#cgName", category, 1000, log)
            select_dropdown(page, "#cropName", crop, 500, log)
            fill_input(page, "#areaShowInHa", area, log)
            fill_input(page, "#expQuintals", exp_yield, log)
            fill_input(page, "#selfQuintals", self_cons, log)

            before = page.locator("#addFarmerYieldsRow tr").count()
            page.locator("button.addfarmerYieldsBtn").first.click()
            deadline = time.time() + 10
            while time.time() < deadline:
                if page.locator("#addFarmerYieldsRow tr").count() > before:
                    break
                page.wait_for_timeout(300)
            log(f"✓ Row {rnum} added.")

        # Save & Next
        page.wait_for_timeout(1500)
        save_btn = page.locator("#submitBtnNext1").first
        save_btn.wait_for(state="visible", timeout=PAGE_TIMEOUT)
        save_btn.click()
        page.wait_for_timeout(3000)
        log("✓ Save & Next clicked.")
        browser.close()
