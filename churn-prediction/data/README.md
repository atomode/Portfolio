# Data

`telco_customer_churn.csv`: the public **IBM Telco Customer Churn** sample dataset, as published in IBM's GitHub repository `IBM/telco-customer-churn-on-icp4d` (file `data/Telco-Customer-Churn.csv`, Apache-2.0). The same data is widely mirrored on Kaggle as "Telco Customer Churn".

- 7,043 customers of a fictional telecom provider, 21 columns: demographics (gender, senior citizen, partner, dependents), account (tenure, contract, paperless billing, payment method, monthly and total charges), services (phone, multiple lines, internet type, six add-on services), and the target `Churn` (left within the last month).
- 1,869 churners (26.5%).
- SHA-256: `16320c9c1ec72448db59aa0a26a0b95401046bef5d02fd3aeb906448e3055e91` (checked on every load by `src/churn/data.py`).
- No personal identifiers beyond an arbitrary customer ID, which is dropped before modelling.

Cleaning (in `src/churn/data.py`): `TotalCharges` is stored as text and is blank for 11 customers. All 11 have `tenure == 0` (joined this month, not yet billed), so blanks are set to 0 rather than imputed or dropped. No other rows are removed.
