# Data

`marketing_campaign.csv`: the public **Customer Personality Analysis** dataset, originally the iFood data-analyst case study and widely mirrored (Kaggle: "Customer Personality Analysis"; GitHub: `nailson/ifood-data-business-analyst-test`, file `ml_project1_data.csv`, which is the copy used here).

- 2,240 customers, 29 columns: birth year, education, marital status, income, children at home, enrolment date, recency, spend on six product categories over the last two years, purchases by channel (web, catalog, store, deals), web visits, five campaign responses, complaints.
- SHA-256: `0aafe07cf235ffe67f0e69e264bdd2cef38aa562fb0ec89d9c22c02d8336d60c`
- No personal identifiers beyond an arbitrary customer ID.

Cleaning (in `src/cltv/data.py`): drop 24 rows with missing income, 3 with birth years before 1940 (1893/1899/1900), and 1 placeholder income of 666,666. 2,212 rows remain.
