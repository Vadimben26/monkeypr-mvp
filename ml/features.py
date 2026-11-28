"""Shared feature engineering for the Monkeypr source-of-funds risk model.

Used both at training time (train_model.py) and at inference time (flask_app.py),
so the API sees exactly the same features the model was trained on.
Pure Python on purpose: no numpy / scikit-learn needed to serve predictions.
"""
import math

INCOME_TYPES = ["salary", "internship", "scholarship", "family_gift", "resale", "freelance",
                "crypto", "betting", "forward_for_someone", "other"]
METHODS = ["bank_transfer", "payment_app", "cheque", "cash", "crypto_wallet"]
PAYERS = ["employer", "platform", "institution", "family", "friend", "unknown"]
EVIDENCE = ["official", "statement_only", "none"]
FREQUENCIES = ["one_off", "weekly", "monthly", "irregular"]
# "irregular" = the amount entered is the TOTAL received over the last 12 months
MULT = {"one_off": 1, "weekly": 52, "monthly": 12, "irregular": 1}
RECURRING = {"weekly", "monthly", "irregular"}
STATUSES = ["student", "working_student", "employed", "other"]

# Human-readable explanation for each feature (shown to the user as "why").
FEATURE_TEXT = {
    "type=family_gift": "Family money without a gift letter is often questioned",
    "type=resale": "Online resale income needs a platform sales report",
    "type=freelance": "Side-hustle income needs invoices",
    "type=crypto": "Crypto gains are hard to trace back to their origin",
    "type=betting": "Betting winnings are a classic laundering cover story",
    "type=forward_for_someone": "Receiving money to pass on is the money-mule pattern",
    "type=other": "The source of this money is unexplained",
    "method=payment_app": "Payment apps show less context than a bank transfer",
    "method=cheque": "Cheques are slower to trace",
    "method=cash": "Cash leaves no trail",
    "method=crypto_wallet": "Crypto wallets need an exchange history",
    "payer=family": "Money from family members needs to be documented",
    "payer=friend": "Payments from friends are hard to justify",
    "payer=unknown": "Money from someone you don't know",
    "evidence=statement_only": "A bank statement shows the money arrived, not why",
    "evidence=none": "No document backs it up",
    "frequency=weekly": "Weekly payments",
    "frequency=monthly": "Recurring monthly payments",
    "frequency=irregular": "Irregular payments are harder to explain",
    "log_amount": "The yearly amount is large",
    "near_threshold": "Amount sits just under a €1k / €10k threshold",
    "share_of_income": "This source is a big share of your total income",
    "young": "Young account holders are the main target of mule recruiters",
    "x_student_large_nonwage": "Large non-salary income for a student with no job",
    "x_young_recurring_stranger": "Young + recurring money from people outside family/work",
    "x_cash_large": "Large cash amount (€1,000+)",
    "x_cash_documented": "Cash, but documented",
}


# Wording when a continuous feature pushes the risk DOWN.
FEATURE_TEXT_LOW = {
    "log_amount": "The amount is small",
    "share_of_income": "Only a small part of your total income",
}


def feature_names():
    names = []
    names += [f"type={t}" for t in INCOME_TYPES[1:]]       # salary = baseline
    names += [f"method={m}" for m in METHODS[1:]]          # bank_transfer = baseline
    names += [f"payer={p}" for p in PAYERS[1:]]            # employer = baseline
    names += [f"evidence={e}" for e in EVIDENCE[1:]]       # official = baseline
    names += [f"frequency={f}" for f in FREQUENCIES[1:]]       # one_off = baseline
    names += [f"status={s}" for s in STATUSES[1:]]         # student = baseline
    names += ["log_amount", "near_threshold", "share_of_income", "young",
              "x_student_large_nonwage", "x_young_recurring_stranger",
              "x_cash_large", "x_cash_documented"]
    return names


def _pick(value, allowed, field):
    if value not in allowed:
        raise ValueError(f"'{field}' must be one of {allowed}, got {value!r}")
    return value


def clean(tx):
    """Validate one transaction dict and fill defaults. Raises ValueError."""
    try:
        amount = float(tx.get("amount", tx.get("transaction_amount")))
    except (TypeError, ValueError):
        raise ValueError("'amount' must be a number (EUR)")
    if not (0 < amount <= 10_000_000):
        raise ValueError("'amount' must be between 0 and 10,000,000")
    freq = tx.get("frequency", "one_off")
    if str(freq) in ("1", "recurring", "true", "True"):
        freq = "monthly"
    elif str(freq) in ("0", "false", "False"):
        freq = "one_off"
    age = tx.get("age", 20)
    try:
        age = int(age)
    except (TypeError, ValueError):
        raise ValueError("'age' must be an integer")
    total = tx.get("total_annual_income")
    if freq not in MULT:
        raise ValueError(f"'frequency' must be one of {FREQUENCIES}, got {freq!r}")
    annual = amount * MULT[freq]
    try:
        total = float(total) if total not in (None, "") else annual
    except (TypeError, ValueError):
        raise ValueError("'total_annual_income' must be a number")
    return {
        "type": _pick(tx.get("type", "other"), INCOME_TYPES, "type"),
        "method": _pick(tx.get("method", "bank_transfer"), METHODS, "method"),
        "payer": _pick(tx.get("payer", "unknown"), PAYERS, "payer"),
        "evidence": _pick(tx.get("evidence", "none"), EVIDENCE, "evidence"),
        "frequency": _pick(freq, FREQUENCIES, "frequency"),
        "status": _pick(tx.get("status", "student"), STATUSES, "status"),
        "age": max(10, min(age, 99)),
        "amount": amount,
        "annual": annual,
        "total_annual_income": max(total, annual),
    }


def vectorize(c):
    """Turn a cleaned transaction into the raw (unscaled) feature vector."""
    x = {n: 0.0 for n in feature_names()}
    for field, prefix, base in [("type", "type", "salary"), ("method", "method", "bank_transfer"),
                                ("payer", "payer", "employer"), ("evidence", "evidence", "official"),
                                ("status", "status", "student")]:
        if c[field] != base:
            x[f"{prefix}={c[field]}"] = 1.0
    if c["frequency"] != "one_off":
        x[f"frequency={c['frequency']}"] = 1.0
    x["log_amount"] = math.log10(c["annual"] + 1)
    a = c["amount"]
    x["near_threshold"] = 1.0 if (900 <= a < 1000 or 9000 <= a < 10000) else 0.0
    x["share_of_income"] = c["annual"] / c["total_annual_income"] if c["total_annual_income"] else 1.0
    x["young"] = 1.0 if c["age"] <= 21 else 0.0
    wage = c["type"] in ("salary", "internship", "scholarship")
    x["x_student_large_nonwage"] = 1.0 if (c["status"] == "student" and not wage and c["annual"] >= 10000) else 0.0
    x["x_young_recurring_stranger"] = 1.0 if (c["age"] <= 21 and c["frequency"] in RECURRING
                                              and c["payer"] in ("friend", "unknown")) else 0.0
    x["x_cash_large"] = 1.0 if (c["method"] == "cash" and a >= 1000) else 0.0
    x["x_cash_documented"] = 1.0 if (c["method"] == "cash" and c["evidence"] == "official") else 0.0
    return [x[n] for n in feature_names()]
