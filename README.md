# Pharmaceutical Sales Data Wrangling

## Task Overview

This project focuses on developing a Python-based data wrangling pipeline to process pharmaceutical sales data from multiple CSV files. The pipeline integrates ERP pharmacy orders, drug pricing master data, and field sales adjustments to produce clean, validated, and analysis-ready sales records.

The primary objective is to ensure data quality, handle invalid records, apply business rules, calculate accurate sales revenue, and generate territory-wise performance summaries before storing the processed results in a database.

## Key Tasks Performed

- **Configuration and Logging:** Load database credentials, file paths, and business rules from configuration files. Maintain execution logs for monitoring and troubleshooting.
- **Data Standardization:** Clean text fields, standardize identifiers, handle missing values, and remove duplicate ERP orders.
- **Data Validation and Quarantine:** Identify invalid records based on mandatory HCP IDs, vial quantities, and drug codes. Route rejected records to a separate quarantine table with appropriate rejection reasons.
- **Data Integration:** Combine validated sales orders with drug pricing information and field sales adjustments.
- **Business Rule Implementation:** Apply field-level overrides, determine effective order status, and enforce maximum rebate limits.
- **Revenue Calculation:** Calculate gross revenue, rebate amounts, cold-chain fees, and final net revenue. Categorize orders into PLATINUM, GOLD, and STANDARD revenue tiers.
- **Territory Performance Analysis:** Generate territory-wise summaries, including valid orders, delivered orders, vial quantities, cold-chain vials, total revenue, and average order revenue.
- **Database Persistence:** Store the final sales records, quarantined records, and territory performance summaries in their respective database tables.

## Technologies Used

- Python
- Pandas
- NumPy
- SQLAlchemy
- PostgreSQL / SQLite
- SQL
- ConfigParser
- Logging
- Git and GitHub

## Expected Outputs

The pipeline produces three database tables:

1. `wrangled_specialty_sales` – Cleaned and transformed pharmaceutical sales records with calculated revenue.
2. `quarantine_rejected_orders` – Invalid records separated with their respective rejection reasons.
3. `territory_performance_summary` – Aggregated sales and revenue performance by territory.

## Task Objective

To build a structured and reusable data processing workflow that improves pharmaceutical sales data quality, ensures consistent business rule application, and provides reliable outputs for downstream reporting and analysis.
