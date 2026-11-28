"""Monkeypr ML API — source-of-funds risk classifier (Flask, PythonAnywhere).

Endpoints
  POST /api/assess       -> full assessment used by the website: {"profile": {...}, "entries": [...]}
                            rules score + ML predictions + final score, alerts, documents, tips
  GET  /                 -> test page with a form (anyone can try the model in a browser)
  GET  /api/health       -> {"status": "ok", ...}
  GET  /api/predict?...  -> predict one source from query parameters
  POST /api/predict      -> {"transactions": [ {...}, ... ]}  or a single {...}

Each source returns: label (Low / Medium / High), probabilities for every
class, confidence, and the top factors that pushed the prediction up or down.
"""
import json
import math
import os

from flask import Flask, jsonify, request

import engine

from features import (EVIDENCE, FEATURE_TEXT, FEATURE_TEXT_LOW, FREQUENCIES, INCOME_TYPES, METHODS, PAYERS, STATUSES,
                      clean, vectorize)

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "model.json")) as f:
    MODEL = json.load(f)

CLASSES = MODEL["classes"]
NAMES = MODEL["features"]
LOW, HIGH = CLASSES.index("Low"), CLASSES.index("High")

app = Flask(__name__)


@app.after_request
def cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return resp


def predict_one(tx):
    c = clean(tx)
    raw = vectorize(c)
    xs = [(v - m) / s if s else 0.0 for v, m, s in zip(raw, MODEL["scaler_mean"], MODEL["scaler_scale"])]
    logits = [b + sum(w * x for w, x in zip(ws, xs)) for ws, b in zip(MODEL["coef"], MODEL["intercept"])]
    mx = max(logits)
    exps = [math.exp(l - mx) for l in logits]
    probs = [e / sum(exps) for e in exps]
    k = max(range(len(probs)), key=probs.__getitem__)

    # Explanation: contribution of each *active* feature to "High vs Low" risk.
    contrib = []
    for i, name in enumerate(NAMES):
        if raw[i] == 0 and name != "log_amount":
            continue
        d = (MODEL["coef"][HIGH][i] - MODEL["coef"][LOW][i]) * xs[i]
        if name == "log_amount" and d > 0 and c["annual"] < 10000:
            continue  # only call an amount "large" when it really is
        if abs(d) > 0.4 and name in FEATURE_TEXT:
            text = FEATURE_TEXT_LOW.get(name, FEATURE_TEXT[name]) if d < 0 else FEATURE_TEXT[name]
            if d < 0 and raw[i] == 1 and name not in ("x_cash_documented",) and name not in FEATURE_TEXT_LOW:
                continue  # a red flag never shows as "reassuring"
            contrib.append({"feature": name, "impact": round(d, 2), "text": text})
    contrib.sort(key=lambda r: -abs(r["impact"]))
    up = [r for r in contrib if r["impact"] > 0][:3]
    down = [r for r in contrib if r["impact"] < 0][:2]

    return {
        "id": tx.get("id"),
        "label": CLASSES[k],
        "class_id": k,
        "confidence": round(probs[k], 3),
        "probabilities": {cl: round(p, 3) for cl, p in zip(CLASSES, probs)},
        "risk_probability": round(probs[HIGH] + 0.5 * probs[CLASSES.index("Medium")], 3),
        "top_risk_factors": up,
        "top_reassuring_factors": down,
    }


@app.route("/api/assess", methods=["POST", "OPTIONS"])
def assess():
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True, silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Send a JSON body with 'profile' and 'entries'"), 400
    try:
        return jsonify(engine.assess(body.get("profile", {}), body.get("entries"), predict_one))
    except ValueError as e:
        return jsonify(error=str(e)), 400


@app.route("/api/health")
def health():
    return jsonify(status="ok", model=MODEL["name"], version=MODEL["version"],
                   algorithm=MODEL["algorithm"], classes=CLASSES, test_accuracy=MODEL["test_accuracy"])


@app.route("/api/predict", methods=["GET", "POST", "OPTIONS"])
def predict():
    if request.method == "OPTIONS":
        return ("", 204)
    try:
        if request.method == "GET":
            if not request.args:
                return jsonify(usage="Add query parameters, e.g. /api/predict?type=crypto&amount=3000"
                                     "&frequency=one_off&method=crypto_wallet&payer=unknown&evidence=none"
                                     "&status=student&age=19",
                               allowed={"type": INCOME_TYPES, "method": METHODS, "payer": PAYERS,
                                        "evidence": EVIDENCE, "frequency": FREQUENCIES, "status": STATUSES})
            return jsonify(predict_one(request.args.to_dict()))
        body = request.get_json(force=True, silent=True)
        if body is None:
            return jsonify(error="Send a JSON body"), 400
        if isinstance(body, dict) and "transactions" in body:
            txs = body["transactions"]
            if not isinstance(txs, list) or not 1 <= len(txs) <= 50:
                return jsonify(error="'transactions' must be a list of 1-50 items"), 400
            return jsonify(results=[predict_one(t) for t in txs])
        return jsonify(predict_one(body))
    except ValueError as e:
        return jsonify(error=str(e)), 400


def _options(name, values, default):
    opts = "".join(f'<option{" selected" if v == default else ""}>{v}</option>' for v in values)
    return f'<label>{name}<select name="{name}">{opts}</select></label>'


@app.route("/")
def home():
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Monkeypr ML API</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{{font-family:system-ui,sans-serif;max-width:720px;margin:40px auto;padding:0 16px;color:#14281d}}
h1{{margin-bottom:4px}}form{{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:20px 0}}
label{{display:flex;flex-direction:column;font-size:13px;gap:4px}}input,select{{padding:8px;border:1px solid #ccc;border-radius:8px}}
button{{grid-column:span 2;padding:12px;border:0;border-radius:10px;background:#1f6f43;color:#fff;font-weight:600;cursor:pointer}}
pre{{background:#f4f7f5;padding:14px;border-radius:10px;overflow:auto;font-size:12px}}code{{background:#f4f7f5;padding:2px 5px;border-radius:4px}}</style></head>
<body><h1>🐒 Monkeypr ML API</h1>
<p>Source-of-funds risk classifier ({MODEL['algorithm']}, test accuracy {MODEL['test_accuracy']:.0%}).
Classes: <b>Low / Medium / High</b> risk that a bank questions this source of money.</p>
<form id="f">{_options('type', INCOME_TYPES, 'crypto')}
<label>amount (EUR)<input name="amount" type="number" value="3000"></label>
{_options('frequency', FREQUENCIES, 'one_off')}{_options('method', METHODS, 'crypto_wallet')}
{_options('payer', PAYERS, 'unknown')}{_options('evidence', EVIDENCE, 'none')}
{_options('status', STATUSES, 'student')}<label>age<input name="age" type="number" value="19"></label>
<button>Predict</button></form><pre id="out">Result appears here</pre>
<p>Endpoints: <code>POST /api/assess</code> (used by the website: rules + ML + final score) · <code>GET /api/health</code> · <code>GET /api/predict?type=…&amp;amount=…</code> ·
<code>POST /api/predict</code> with <code>{{"transactions":[…]}}</code></p>
<script>document.getElementById('f').onsubmit=async e=>{{e.preventDefault();
const q=new URLSearchParams(new FormData(e.target));const r=await fetch('/api/predict?'+q);
document.getElementById('out').textContent=JSON.stringify(await r.json(),null,2)}}</script></body></html>"""


if __name__ == "__main__":
    app.run(debug=True, port=5001)
