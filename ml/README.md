# Monkeypr ML model: source-of-funds risk classifier

**Purpose:** for each source of money a young user declares, predict how likely a bank is to question it during AML / source-of-funds checks: **Low / Medium / High** risk, with the probability of each class and the factors behind it.

| | |
|---|---|
| Inputs | type of income, amount, frequency (one-off / weekly / monthly / irregular), payment method, who paid, proof available, user status, age, total yearly income |
| Output | `label`, `probabilities` {Low, Medium, High}, `confidence`, `risk_probability`, `top_risk_factors`, `top_reassuring_factors` |
| Algorithm | multinomial logistic regression (scikit-learn), standardised one-hot + engineered features |
| Data | 6,000 synthetic cases (`dataset.csv`) labelled from public AML red flags (FATF money-mule typologies, EBA risk factors) + noise |
| Test accuracy | 83.0% (macro F1 0.81) vs 50.3% majority baseline; random forest 82.5%. Low is never confused with High |

Logistic regression was chosen over the random forest: same accuracy, and every prediction can be explained factor by factor, which matters because AML decisions must be explainable.

## Files
- `train_model.py`: generates the data, trains + compares models, exports `model.json`, `metrics.json`, plots
- `features.py`: feature engineering shared by training and the API
- `flask_app.py`: the API (pure Python inference, no scikit-learn or pickle on the server)
- `model.json`: trained coefficients + scaler

## API
- `GET /`: test form in the browser
- `GET /api/health`
- `GET /api/predict?type=crypto&amount=3000&frequency=one_off&method=crypto_wallet&payer=unknown&evidence=none&status=student&age=19`
- `POST /api/predict` with `{"transactions": [{...}, ...]}`

## Deploy on PythonAnywhere
1. Files → upload `flask_app.py`, `engine.py`, `features.py`, `model.json` into `/home/<user>/monkeypr/`
2. Web → Add a new web app → Manual configuration → Python 3.10+
3. WSGI file: replace the content with
   ```python
   import sys
   sys.path.insert(0, "/home/<user>/monkeypr")
   from flask_app import app as application
   ```
4. Reload → open `https://<user>.pythonanywhere.com/api/health`
5. The website calls `https://monkeypr.pythonanywhere.com/api/assess` by default; to use another host, set `NEXT_PUBLIC_API_BASE=https://<user>.pythonanywhere.com` on Vercel and redeploy

## Limitations
- Labels are synthetic: the model learns our encoding of public red flags, not real bank decisions. It needs retraining on real, labelled cases (e.g. from a partner bank) before production.
- Linear model: interactions only exist where we engineered them.
- Possible bias: age and status are inputs; they must never be used to deny service, only to explain what a bank may ask.
