"""Monkeypr assessment engine: all the scoring runs here, on PythonAnywhere.

assess(profile, entries) returns the full result the website displays:
  1. explainable AML rules  -> rules score, reasons, documents, pattern alerts, tips
  2. ML model (model.json)  -> Low / Medium / High + probabilities + factors per source
  3. final score = 70% rules + 30% ML, and a band (Bank-ready ... High risk)
The website only sends the user's answers (never the name) and shows this result.
"""
from features import EVIDENCE, FREQUENCIES, INCOME_TYPES, METHODS, MULT, PAYERS, STATUSES

RULES_WEIGHT = 0.7
PURPOSES = ["open_account", "large_deposit", "rent", "loan", "other"]

TYPE_LABEL = {
    "salary": "Job / part-time salary", "internship": "Internship stipend",
    "scholarship": "Scholarship or grant", "family_gift": "Gift or allowance from family",
    "resale": "Selling items online (Vinted, eBay…)", "freelance": "Freelance / side hustle",
    "crypto": "Crypto or trading gains", "betting": "Betting or gaming winnings",
    "forward_for_someone": "Money I received to pass on to someone else", "other": "Other",
}
TYPE_POINTS = {"salary": 0, "internship": 0, "scholarship": 0, "family_gift": 5, "resale": 8, "freelance": 8,
               "crypto": 22, "betting": 22, "forward_for_someone": 70, "other": 15}
METHOD_POINTS = {"bank_transfer": 0, "cheque": 3, "payment_app": 5, "cash": 18, "crypto_wallet": 15}
PAYER_POINTS = {"employer": 0, "platform": 0, "institution": 0, "family": 3, "friend": 8, "unknown": 25}
EVIDENCE_POINTS = {"official": 0, "statement_only": 10, "none": 22}

DOCUMENTS = {
    "salary": ["Employment contract", "Last 3 payslips"],
    "internship": ["Internship agreement (convenio / convention de stage)", "Stipend payslips"],
    "scholarship": ["Award letter from the institution"],
    "family_gift": ["Signed gift letter from the family member", "Transfer coming from their own bank account"],
    "resale": ["Annual sales report from the platform", "Screenshots of sold listings"],
    "freelance": ["Invoices issued", "Self-employed / freelancer registration"],
    "crypto": ["Exchange transaction history (buy & sell)", "Proof of the money originally invested"],
    "betting": ["Account statement from a licensed operator showing the win"],
    "forward_for_someone": ["Do NOT forward the money — contact your bank first"],
    "other": ["Any document explaining where the money came from"],
}


class InputError(ValueError):
    pass


def _check(value, allowed, field):
    if value not in allowed:
        raise InputError(f"'{field}' must be one of {allowed}, got {value!r}")
    return value


def clean_profile(p):
    if not isinstance(p, dict):
        raise InputError("'profile' must be an object")
    try:
        age = int(p.get("age", 20))
    except (TypeError, ValueError):
        raise InputError("'profile.age' must be an integer")
    return {"age": max(10, min(age, 99)),
            "status": _check(p.get("status", "student"), STATUSES, "profile.status"),
            "purpose": _check(p.get("purpose", "other"), PURPOSES, "profile.purpose")}


def clean_entry(e, i):
    if not isinstance(e, dict):
        raise InputError("each entry must be an object")
    try:
        amount = float(e.get("amount"))
    except (TypeError, ValueError):
        raise InputError("'amount' must be a number")
    if not (0 < amount <= 10_000_000):
        raise InputError("'amount' must be between 0 and 10,000,000")
    return {"id": str(e.get("id", i)), "amount": amount,
            "type": _check(e.get("type"), INCOME_TYPES, "type"),
            "frequency": _check(e.get("frequency", "one_off"), FREQUENCIES, "frequency"),
            "method": _check(e.get("method"), METHODS, "method"),
            "payer": _check(e.get("payer"), PAYERS, "payer"),
            "evidence": _check(e.get("evidence"), EVIDENCE, "evidence")}


def annualise(e):
    return e["amount"] * MULT[e["frequency"]]


def score_entry(e):
    r = TYPE_POINTS[e["type"]] + METHOD_POINTS[e["method"]] + PAYER_POINTS[e["payer"]] + EVIDENCE_POINTS[e["evidence"]]
    reasons = []
    if e["type"] == "other":
        reasons.append("An unexplained source is something banks check closely")
    elif TYPE_POINTS[e["type"]] >= 15:
        reasons.append(f"{TYPE_LABEL[e['type']]} is a source banks check closely")
    if e["method"] == "cash":
        reasons.append("Cash leaves no trail — the bank cannot see where it came from")
    if e["method"] == "crypto_wallet":
        reasons.append("Crypto wallets need an exchange history to be traced")
    if e["payer"] == "unknown":
        reasons.append("Money from someone you don't know is the #1 money-mule warning sign")
    if e["payer"] == "friend":
        reasons.append("Payments from friends are hard to justify without context")
    if e["evidence"] == "none":
        reasons.append("No document to back it up")
    if e["evidence"] == "statement_only":
        reasons.append("A bank statement shows the money arrived, not why")
    if e["method"] == "cash" and e["amount"] >= 1000:
        reasons.append("Cash amounts of €1,000+ often trigger questions or legal limits on cash payments")
    if not reasons:
        reasons.append("Clear, traceable and documented")
    docs = list(DOCUMENTS[e["type"]])
    if e["method"] == "cash":
        docs.append("Proof of where the cash came from before it was deposited")
    return {"entry": e, "annual": annualise(e), "risk": min(100, r), "reasons": reasons, "documents": docs}


def _aggregate(rows):
    """60% amount-weighted average + 40% riskiest *material* source (>= €500/yr or >= 10% of total)."""
    total = sum(a for a, _ in rows)
    weighted = sum(v * a / total for a, v in rows) if total > 0 else 0
    material = [v for a, v in rows if a >= 500 or (total > 0 and a / total >= 0.1)]
    return 0.6 * weighted + 0.4 * (max(material) if material else 0)


PAYER_TEXT = {"employer": "an employer", "platform": "a platform", "institution": "an official body",
              "family": "a family member", "friend": "a friend", "unknown": "someone you don't know"}

PURPOSE_ADVICE = {
    "open_account": ("To open a bank account, expect to show", [
        "ID card or passport", "Proof of address",
        "Proof of where the money you will deposit comes from (the documents below)"]),
    "large_deposit": ("To explain a large deposit, prepare", [
        "The document behind the deposit itself (sale contract, gift letter, exchange history…)",
        "A short dated and signed explanation",
        "Tip: tell your bank before you deposit, not after"]),
    "rent": ("To rent a flat, landlords usually ask for", [
        "Your last 3 payslips or proof of regular income",
        "A guarantor's ID and proof of income",
        "Your Monkeypr bank-ready statement, to explain income without a payslip"]),
    "loan": ("For a student loan or credit, lenders look at", [
        "Regular, documented income (payslips, scholarship letter)",
        "Your last 3 bank statements",
        "A guarantor if your income is irregular"]),
}


def consistency_issues(e, profile):
    """Answers that contradict each other: banks check that your story holds together."""
    out = []
    wage = e["type"] in ("salary", "internship")
    if wage and profile["status"] == "student":
        out.append(f"You said you're a student without a job, but you declared a {'salary' if e['type'] == 'salary' else 'paid internship'}")
    if wage and e["payer"] not in ("employer", "institution"):
        out.append(f"A salary should come from an employer, not from {PAYER_TEXT[e['payer']]}")
    if e["type"] == "scholarship" and e["payer"] != "institution":
        out.append(f"A scholarship should come from a school or official body, not from {PAYER_TEXT[e['payer']]}")
    if e["type"] == "family_gift" and e["payer"] != "family":
        out.append(f"Declared as a family gift, but paid by {PAYER_TEXT[e['payer']]}")
    if e["method"] == "crypto_wallet" and e["type"] not in ("crypto", "other", "forward_for_someone"):
        out.append("Received in a crypto wallet, which doesn't match this kind of income")
    return out


def band_for(score):
    if score < 25:
        return {"label": "Bank-ready", "tone": "green",
                "summary": "Your money is clear and documented. Download your proof and you're good to go."}
    if score < 50:
        return {"label": "Almost there", "tone": "amber",
                "summary": "A few documents missing. Gather them and your file will be solid."}
    if score < 75:
        return {"label": "Expect questions", "tone": "orange",
                "summary": "A bank would likely ask you to explain several items. Fix the red points before you apply."}
    return {"label": "High risk — act now", "tone": "red",
            "summary": "This looks like what banks flag as suspicious. Read the alerts carefully before moving any money."}


def assess(raw_profile, raw_entries, predict):
    """predict(tx_dict) -> ML result dict (from flask_app.predict_one)."""
    profile = clean_profile(raw_profile)
    if not isinstance(raw_entries, list) or not 1 <= len(raw_entries) <= 30:
        raise InputError("'entries' must be a list of 1-30 sources")
    entries = [clean_entry(e, i) for i, e in enumerate(raw_entries)]
    results = [score_entry(e) for e in entries]
    issues = []
    for r in results:
        found = consistency_issues(r["entry"], profile)
        if found:
            r["risk"] = min(100, r["risk"] + 10)
            r["reasons"] = [x for x in r["reasons"] if x != "Clear, traceable and documented"] + found
            issues += found
    total = sum(r["annual"] for r in results)
    flags, tips = [], []

    # ---- ML model, one prediction per source
    for r in results:
        e = r["entry"]
        r["ml"] = predict({**e, "status": profile["status"], "age": profile["age"], "total_annual_income": total})

    # ---- pattern-level alerts
    if any(e["type"] == "forward_for_someone" for e in entries):
        flags.append({"severity": "critical", "title": "Possible money-mule pattern", "points": 35,
                      "detail": "Receiving money to pass it on for someone else is how criminals launder money through "
                                "young people's accounts. Even if you keep nothing, you can lose your bank account and "
                                "face prosecution. Stop, don't forward it, and talk to your bank."})
    near = [e for e in entries if 900 <= e["amount"] < 1000 or 9000 <= e["amount"] < 10000]
    if len(near) >= 2:
        flags.append({"severity": "warning", "title": "Amounts just below reporting thresholds", "points": 15,
                      "detail": "Several amounts sit just under €1,000 or €10,000. Banks are trained to spot this "
                                "'structuring' pattern, even when it's a coincidence. Be ready to explain each one."})
    cash = sum(r["annual"] for r in results if r["entry"]["method"] == "cash")
    if total > 0 and cash / total > 0.4:
        flags.append({"severity": "warning", "title": "Most of your money is cash", "points": 10,
                      "detail": f"{round(cash / total * 100)}% of your income arrives in cash. Deposit it regularly "
                                "and keep a record of where each amount came from."})
    if any(r["entry"]["payer"] in ("unknown", "friend") and r["entry"]["evidence"] == "none" and r["annual"] >= 1000
           for r in results):
        flags.append({"severity": "warning", "title": "Undocumented money from third parties", "points": 10,
                      "detail": "At least €1,000 a year comes from people outside your family or work, with no paperwork."})
    if issues:
        flags.append({"severity": "warning", "title": "Your answers don't add up", "points": 10,
                      "detail": "Banks check that your story is consistent. " + "; ".join(issues[:3]) +
                                ". Fix the answer if it was a mistake, or be ready to explain it."})
    if profile["status"] == "student" and total > 25000:
        flags.append({"severity": "warning", "title": "Income high for your profile", "points": 10,
                      "detail": "You told us you're a student without a job, but over €25,000 a year comes in. Banks "
                                "compare money in with your profile — make sure the paperwork tells the story."})
    if profile["age"] < 18 and total > 5000:
        flags.append({"severity": "info", "title": "Under 18 with significant income", "points": 5,
                      "detail": "Minors' accounts are usually linked to a parent. Expect your bank to ask a parent or "
                                "guardian to confirm the source."})
    if any(e["frequency"] == "one_off" and e["amount"] >= 10000 for e in entries):
        flags.append({"severity": "info", "title": "Large one-off amount", "points": 5,
                      "detail": "Single amounts of €10,000 or more usually trigger enhanced checks. A clear document "
                                "for it matters more than anything else in your file."})
    # ---- educational tips
    types = {e["type"] for e in entries}
    if "resale" in types:
        tips.append("Selling online: under EU rules (DAC7), platforms like Vinted report sellers with 30+ sales or "
                    "€2,000+ per year to the tax authorities. Keep your sales report.")
    if "family_gift" in types:
        tips.append("Family money: a short signed gift letter + a transfer from their account turns 'random deposit' "
                    "into 'documented gift'.")
    if "crypto" in types:
        tips.append("Crypto: gains are generally taxable when you sell. Download your full exchange history once a "
                    "year — exchanges can close.")
    if any(e["method"] == "cash" for e in entries):
        tips.append("Cash: deposit it soon after you receive it and write down who paid you and why. A cash diary is "
                    "better than nothing.")
    if "freelance" in types:
        tips.append("Side hustle: once it's regular, you usually need to register (e.g. micro-entrepreneur in France, "
                    "autónomo in Spain).")
    tips.append("Never lend your bank account, card or login to anyone — not even for a 'quick favour'.")

    # ---- scores
    rules_score = min(100, round(_aggregate([(r["annual"], r["risk"]) for r in results])
                                 + sum(f["points"] for f in flags)))
    ml_score = round(100 * _aggregate([(r["annual"], r["ml"]["risk_probability"]) for r in results]))
    score = round(RULES_WEIGHT * rules_score + (1 - RULES_WEIGHT) * ml_score)

    # ---- one combined risk per source (same 70/30 blend), so the user sees a single verdict
    for r in results:
        r["score"] = round(RULES_WEIGHT * r["risk"] + (1 - RULES_WEIGHT) * 100 * r["ml"]["risk_probability"])
        r["level"] = "low" if r["score"] < 25 else "medium" if r["score"] < 50 else "high"

    return {"score": score, "rulesScore": rules_score, "mlScore": ml_score, "rulesWeight": RULES_WEIGHT,
            "band": band_for(score), "totalAnnual": total,
            "purpose": ({"title": PURPOSE_ADVICE[profile["purpose"]][0], "items": PURPOSE_ADVICE[profile["purpose"]][1]}
                        if profile["purpose"] in PURPOSE_ADVICE else None), "entries": results, "flags": flags, "tips": tips}
