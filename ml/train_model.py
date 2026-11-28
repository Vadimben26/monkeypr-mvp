"""Monkeypr — train the source-of-funds risk classifier.

Steps
1. Generate a synthetic dataset of young people's income sources (no real data
   is available: banks don't publish labelled AML data). Labels Low / Medium /
   High come from a scoring function built on public AML red flags
   (FATF money-mule typologies, EBA ML/TF risk factors guidelines) + noise.
2. Train two models: multinomial logistic regression and a random forest.
3. Keep logistic regression: almost the same accuracy, but every prediction can
   be explained feature by feature (regulators expect explainable AML decisions).
4. Export the model as plain JSON (coefficients + scaler) so the PythonAnywhere
   API needs no scikit-learn / pickle, so there are no version-mismatch errors.

Run:  python3 train_model.py     (writes dataset.csv, model.json, metrics.json, confusion_matrix.png)
"""
import json
import math
import os
import random

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

from features import (EVIDENCE, FREQUENCIES, INCOME_TYPES, METHODS, MULT, PAYERS, RECURRING, STATUSES,
                      clean, feature_names, vectorize)

HERE = os.path.dirname(os.path.abspath(__file__))
rng = random.Random(42)
np.random.seed(42)
CLASSES = ["Low", "Medium", "High"]
N = 6000

# ---------------------------------------------------------------- 1. data ---
TYPE_W = dict(zip(INCOME_TYPES, [0.30, 0.08, 0.06, 0.14, 0.12, 0.07, 0.07, 0.03, 0.03, 0.10]))
AMOUNT = {  # (median EUR, spread) of a single payment, lognormal
    "salary": (700, 0.5), "internship": (600, 0.4), "scholarship": (2500, 0.7),
    "family_gift": (800, 1.1), "resale": (90, 0.9), "freelance": (400, 0.9),
    "crypto": (1500, 1.3), "betting": (300, 1.3), "forward_for_someone": (1500, 0.8), "other": (700, 1.2),
}
FREQ_W = {  # one_off, weekly, monthly, irregular
    "salary": [.03, .15, .80, .02], "internship": [.05, .02, .90, .03], "scholarship": [.50, 0, .40, .10],
    "family_gift": [.45, .02, .33, .20], "resale": [.15, .02, .13, .70], "freelance": [.20, .05, .30, .45],
    "crypto": [.35, 0, .10, .55], "betting": [.30, .05, .05, .60], "forward_for_someone": [.40, .15, .30, .15],
    "other": [.45, .05, .20, .30],
}
METHOD_W = {  # likely payment method per source type
    "salary": [.93, .02, .02, .03, 0], "internship": [.95, .02, .01, .02, 0],
    "scholarship": [.97, 0, .03, 0, 0], "family_gift": [.55, .2, .05, .2, 0],
    "resale": [.2, .7, 0, .1, 0], "freelance": [.5, .3, .02, .18, 0],
    "crypto": [.35, .05, 0, .05, .55], "betting": [.6, .2, 0, .2, 0],
    "forward_for_someone": [.6, .25, 0, .1, .05], "other": [.35, .25, .05, .3, .05],
}
PAYER_W = {
    "salary": [.95, .02, 0, .02, .01, 0], "internship": [.9, 0, .1, 0, 0, 0],
    "scholarship": [0, 0, 1, 0, 0, 0], "family_gift": [0, 0, 0, .92, .05, .03],
    "resale": [0, .8, 0, 0, .1, .1], "freelance": [.3, .4, 0, .05, .15, .1],
    "crypto": [0, .7, 0, .05, .1, .15], "betting": [0, .85, 0, 0, .1, .05],
    "forward_for_someone": [0, 0, 0, .05, .35, .6], "other": [.1, .1, .05, .25, .25, .25],
}
EVID_W = {  # (official, statement_only, none)
    "salary": [.75, .2, .05], "internship": [.75, .2, .05], "scholarship": [.85, .12, .03],
    "family_gift": [.15, .45, .4], "resale": [.35, .45, .2], "freelance": [.4, .35, .25],
    "crypto": [.35, .35, .3], "betting": [.3, .4, .3], "forward_for_someone": [.02, .3, .68],
    "other": [.1, .35, .55],
}


def choice(options, weights):
    return rng.choices(options, weights=weights, k=1)[0]


def sample_row():
    t = choice(INCOME_TYPES, [TYPE_W[x] for x in INCOME_TYPES])
    med, sd = AMOUNT[t]
    amount = round(math.exp(math.log(med) + rng.gauss(0, sd)), 2)
    if rng.random() < 0.04:  # a few people structure deposits just under thresholds
        amount = rng.choice([rng.uniform(900, 999), rng.uniform(9000, 9999)])
    amount = min(max(amount, 5), 250_000)
    age = rng.choices(range(16, 27), weights=[3, 5, 9, 10, 10, 9, 8, 7, 6, 5, 4])[0]
    status = choice(STATUSES, [.45, .3, .2, .05] if age < 23 else [.2, .25, .5, .05])
    if t == "salary" and status == "student":
        status = "working_student"
    tx = {
        "type": t, "amount": amount,
        "frequency": choice(FREQUENCIES, FREQ_W[t]),
        "method": choice(METHODS, METHOD_W[t]), "payer": choice(PAYERS, PAYER_W[t]),
        "evidence": choice(EVIDENCE, EVID_W[t]), "status": status, "age": age,
    }
    if tx["frequency"] == "weekly":
        tx["amount"] = round(max(5, amount / 4.3), 2)            # a weekly amount
    elif tx["frequency"] == "irregular":
        tx["amount"] = round(amount * rng.uniform(3, 12), 2)     # total over 12 months
    annual = tx["amount"] * MULT[tx["frequency"]]
    # other income the person has (so 'share of income' varies)
    tx["total_annual_income"] = round(annual + max(0, rng.gauss(6000, 5000)) * (status != "student"), 2)
    return tx


def ground_truth(c):
    """Latent AML risk built from public red flags. NOT the app's rule engine:
    it has interactions and noise, so the model has to learn the patterns."""
    z = {"salary": 0, "internship": 0, "scholarship": 0, "family_gift": .4, "resale": .5, "freelance": .5,
         "crypto": 1.3, "betting": 1.4, "forward_for_someone": 4.0, "other": 1.1}[c["type"]]
    z += {"bank_transfer": 0, "payment_app": .3, "cheque": .3, "cash": 1.4, "crypto_wallet": 1.2}[c["method"]]
    z += {"employer": 0, "platform": .1, "institution": 0, "family": .3, "friend": 1.0, "unknown": 2.3}[c["payer"]]
    z += {"official": 0, "statement_only": .8, "none": 1.7}[c["evidence"]]
    z += 0.9 * max(0, math.log10(c["annual"] + 1) - 3)          # bigger money, more scrutiny
    a = c["amount"]
    if 900 <= a < 1000 or 9000 <= a < 10000:
        z += 1.0                                                   # structuring
    wage = c["type"] in ("salary", "internship", "scholarship")
    if c["status"] == "student" and not wage and c["annual"] >= 10000:
        z += 1.3                                                   # income doesn't fit profile
    if c["frequency"] == "irregular" and not wage:
        z += 0.3                                                   # irregular flows are harder to explain
    if c["age"] <= 21 and c["frequency"] in RECURRING and c["payer"] in ("friend", "unknown"):
        z += 1.6                                                   # mule recruitment pattern
    if c["method"] == "cash" and a >= 1000:
        z += 1.0
    if c["method"] == "cash" and c["evidence"] == "official":
        z -= 0.8
    if not wage and c["annual"] / c["total_annual_income"] > 0.6:
        z += 0.4
    z += rng.gauss(0, 0.7)                                         # real life is noisy
    return 0 if z < 2.2 else (1 if z < 4.3 else 2)


rows = []
for _ in range(N):
    raw = sample_row()
    c = clean(raw)
    rows.append({**raw, "risk_label": CLASSES[ground_truth(c)]})
df = pd.DataFrame(rows)
df.to_csv(os.path.join(HERE, "dataset.csv"), index=False)

# ---------------------------------------------------------------- 2. train --
names = feature_names()
X = np.array([vectorize(clean(r)) for r in rows])
y = np.array([CLASSES.index(r["risk_label"]) for r in rows])
X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.25, random_state=42, stratify=y)

scaler = StandardScaler().fit(X_tr)
lr = LogisticRegression(max_iter=3000, C=1.0).fit(scaler.transform(X_tr), y_tr)
rf = RandomForestClassifier(n_estimators=300, max_depth=12, random_state=42).fit(X_tr, y_tr)

p_lr = lr.predict(scaler.transform(X_te))
p_rf = rf.predict(X_te)
baseline = np.bincount(y_tr).argmax()

metrics = {
    "n_rows": N, "n_features": len(names),
    "class_balance": {k: int(v) for k, v in df["risk_label"].value_counts().items()},
    "baseline_majority_accuracy": round(float((y_te == baseline).mean()), 3),
    "logistic_regression": {"accuracy": round(accuracy_score(y_te, p_lr), 3),
                            "macro_f1": round(f1_score(y_te, p_lr, average="macro"), 3)},
    "random_forest": {"accuracy": round(accuracy_score(y_te, p_rf), 3),
                      "macro_f1": round(f1_score(y_te, p_rf, average="macro"), 3)},
    "lr_report": classification_report(y_te, p_lr, target_names=CLASSES, output_dict=True),
    "lr_confusion_matrix": confusion_matrix(y_te, p_lr).tolist(),
}
with open(os.path.join(HERE, "metrics.json"), "w") as f:
    json.dump(metrics, f, indent=2)

# -------------------------------------------------------------- 3. export ---
model = {
    "name": "monkeypr-source-of-funds-risk", "version": "2.0", "algorithm": "multinomial logistic regression",
    "classes": CLASSES, "features": names,
    "scaler_mean": scaler.mean_.tolist(), "scaler_scale": scaler.scale_.tolist(),
    "coef": lr.coef_.tolist(), "intercept": lr.intercept_.tolist(),
    "test_accuracy": metrics["logistic_regression"]["accuracy"],
}
with open(os.path.join(HERE, "model.json"), "w") as f:
    json.dump(model, f)

# --------------------------------------------------------------- 4. plots ---
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cm = np.array(metrics["lr_confusion_matrix"])
    fig, ax = plt.subplots(figsize=(4.2, 3.6), dpi=200)
    ax.imshow(cm, cmap="Greens")
    ax.set_xticks(range(3), CLASSES); ax.set_yticks(range(3), CLASSES)
    ax.set_xlabel("Predicted"); ax.set_ylabel("Actual")
    for i in range(3):
        for j in range(3):
            ax.text(j, i, cm[i, j], ha="center", va="center", color="white" if cm[i, j] > cm.max() / 2 else "black")
    ax.set_title("Confusion matrix (test set)")
    fig.tight_layout(); fig.savefig(os.path.join(HERE, "confusion_matrix.png"))

    w = lr.coef_[2] - lr.coef_[0]  # pushes toward High vs Low
    order = np.argsort(w)
    fig, ax = plt.subplots(figsize=(6, 7), dpi=200)
    ax.barh([names[i] for i in order], w[order], color=["#3b8f5a" if v < 0 else "#c2410c" for v in w[order]])
    ax.set_title("What pushes a source towards High risk"); ax.axvline(0, color="#888", lw=.8)
    fig.tight_layout(); fig.savefig(os.path.join(HERE, "feature_weights.png"))
except Exception as e:  # plots are optional
    print("plots skipped:", e)

print(json.dumps({k: v for k, v in metrics.items() if k not in ("lr_report",)}, indent=2))
