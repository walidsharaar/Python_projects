# Enterprise Users Engagement & Retention Project

## 1. Executive Summary

ABC is an end-to-end B2B SaaS analytics solution designed to centralize data management for enterprise product creators. This repository demonstrates a robust Data Engineering and BI pipeline that transforms raw transactional data into actionable insights focused on user engagement, retention, and conversion optimization.
The project addresses the critical business question: "How does user engagement impact retention and conversions over time?"

## Key Features

- Data Gathering Layer: Simulated integration of enterprise customer data following a BigQuery-optimized schema.
- Data Transformation Layer: SQL-based logic for cohort analysis, churn risk scoring, and engagement segmentation.
- Data Visualization Layer: A high-fidelity Streamlit dashboard providing descriptive, diagnostic, and predictive analytics.
- Predictive Analytics: Integrated ML-based Churn Risk scoring to identify at-risk users before they drop off.

## 3. Data Schema & Source

- The platform is built to interface with Google BigQuery.
- Table Path: big-query-348313.Churn.Churn
- Fields include:
```
CustomerId, Surname, CreditScore, Geography, Gender, Age, Tenure, Balance, NumOfProducts, HasCrCard, IsActiveMember, EstimatedSalary, Exited.
```

## 4. Technical Architecture

- Extraction: Fetching high-volume enterprise data (1000+ records) from BigQuery.
- Processing: Standardizing columns and calculating derived metrics (e.g., Trial-to-Paid conversion funnels).
- Visualization: - Strategic Overview: KPI tracking for C-level stakeholders.
- Engagement Analytics: Feature adoption tracking (Free vs. Paid tiers).
- Predictive Churn: Predictive modeling for Customer Success teams.
- Client Portal: Self-service analytics for enterprise end-users.

## 5. Screenshots
<img width="1887" height="837" alt="image" src="https://github.com/user-attachments/assets/56bb9bc9-3f0f-4173-a70c-21736d46a1ed" />
<br/>
<img width="1638" height="887" alt="image" src="https://github.com/user-attachments/assets/d4f30b9f-e34b-4249-8769-dc2e0f721ce0" />
<br/>

<img width="1638" height="837" alt="image" src="https://github.com/user-attachments/assets/ad666383-74d6-4fee-b75d-b017ba2b9bff" />
<br/>
<img width="1655" height="871" alt="image" src="https://github.com/user-attachments/assets/ae7c4e6e-a38f-4341-87c3-e0b7d6608071" />/
<br/>
<img width="1668" height="763" alt="image" src="https://github.com/user-attachments/assets/0709bd72-51aa-41e4-8782-b5ba14fe247b" />





## 5. SQL Analytics Preview

- The project includes a library of advanced SQL queries designed for BigQuery, including:
- Churn Correlation: Analyzing IsActiveMember impact on retention.
- Salary Bracketing: Identifying high-value cohorts at risk of churn.
