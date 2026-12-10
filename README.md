# Portfolio

Data and software projects, most of them centered on **health-benefits administration (TPA)**: file ingestion, APIs, reporting and machine learning. Datasets are synthetic or public; no real member or patient data is used anywhere.

| Project | What it shows | Stack | Links |
|---|---|---|---|
| **Healthcare TPA Platform** | Full-stack platform for employers, plans, members and enrollments: REST API, relational model, field-level PHI/PII encryption, JWT with refresh-token rotation, RBAC, immutable audit log | FastAPI, PostgreSQL, Redis, MinIO, Next.js | [Code](./healthcare-tpa-platform/) |
| **ReportIQ** | Self-service reporting: dashboards, drag-and-drop report builder, AI-generated analysis with Claude, scheduled report delivery | React, TypeScript, Claude API | [Code](./reportiq/) · [Live demo](https://atomode.github.io/portfolio/reportiq/) |
| **Customer Churn Prediction** | Churn classifier tuned for recall, with EDA and feature engineering | Python, scikit-learn, XGBoost | [Code](./churn-prediction/) |
| **Customer Segmentation & LTV** | K-means segmentation and random-forest lifetime-value prediction | Python, scikit-learn | [Code](./customer-segmentation-ltv/) |
| **Eligibility File Processor** | Validates and loads 834-style eligibility files into Postgres, plus an HRIS API to benefits-warehouse sync | Python, PostgreSQL | [Repo](https://github.com/atomode/eligibility-file-processor) |

Each folder has its own README with setup steps, design notes and results.
