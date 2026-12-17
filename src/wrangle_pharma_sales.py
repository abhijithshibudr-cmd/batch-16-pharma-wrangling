
#####################################################################
# Script_name: wrangle_pharma_sales.py
#
# Objective:
# This script reads pharmaceutical sales data from three CSV files, standardizes and validates
# the records, identifies invalid orders, applies business rules, calculates revenue, generates
# territory-wise performance summaries, and loads the processed results into the database.
#
# Created by: Abhijith Shibu
#
# Created on: 17-12-2026
#
# Modified on: 17-12-2026
#
# Modified by: Abhijith Shibu
#####################################################################

# Pseudocode:
# 1. Initialize the data wrangling process.
# 2. Read database settings, file paths and
#    business rules from the configuration file.
# 3. Configure logging and database connection.
# 4. Create the required database tables.
# 5. Read the three CSV files and standardize data.
# 6. Remove duplicates and validate ERP orders.
# 7. Separate invalid records into quarantine.
# 8. Merge valid data and apply business rules.
# 9. Calculate revenue and territory-wise summaries.
# 10. Load results into database tables and log
#     execution status and record counts.



# ================================================================================================
# IMPORT REQUIRED LIBRARIES
# ================================================================================================

import configparser
import logging
import sys
import pathlib

import pandas as pd
import numpy as np

from sqlalchemy import create_engine, text
from datetime import datetime

# ================================================================================================
# PART A: CONFIGURATION, LOGGING & SCHEMA SETUP
# ================================================================================================

# Step 1: Resolve the project directory dynamically.
BASE_DIR = pathlib.Path(__file__).resolve().parent.parent

# Step 2: Define paths for configuration, SQL files, CSV files and logs.
CONFIG_FILE = BASE_DIR / "config" / "settings.ini"
SQL_DIR = BASE_DIR / "sql"
DATA_DIR = BASE_DIR / "data"/"incoming"
LOG_FILE = BASE_DIR / "logs" / "wrangle_pharma_sales_17-12-26.log"

# Step 3: Load configuration settings.
config = configparser.ConfigParser()
config.read(CONFIG_FILE)

# Step 4: Read database connection settings.
DATABASE_URL = config.get(
    "database",
    "url",
    fallback="sqlite:///data/pharma_ops.db"
)

# Step 5: Read business thresholds from configuration.
MAX_ALLOWED_REBATE_PCT = config.getfloat(
    "business_rules",
    "max_allowed_rebate_pct",
    fallback=25.0
)

COLD_CHAIN_SURCHARGE_PER_VIAL = config.getfloat(
    "business_rules",
    "cold_chain_surcharge_per_vial",
    fallback=15.0
)

PLATINUM_THRESHOLD = config.getfloat(
    "business_rules",
    "platinum_threshold",
    fallback=10000.0
)

GOLD_THRESHOLD = config.getfloat(
    "business_rules",
    "gold_threshold",
    fallback=4000.0
)


# Step 6: Configure logging to write records to both the terminal and log file.
# Configure logging to write to both terminal and log file.
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s,%(msecs)03d | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(LOG_FILE, encoding="utf-8")
    ],
    force=True
)

logger = logging.getLogger(__name__)
# Step 7: Establish the SQLAlchemy database engine.
engine = create_engine(DATABASE_URL)


def setup_database():

    """Create the required database tables using the SQL schema file."""

    schema_file = SQL_DIR / "create_wrangled_tables.sql"

    logger.info("Executing database schema setup.")

    with engine.begin() as conn:

        # Read the SQL commands from the schema file.
        sql_commands = schema_file.read_text(encoding="utf-8")

        # Execute each SQL statement separately.
        for statement in sql_commands.split(";"):

            if statement.strip():
                conn.execute(text(statement))

    logger.info("Database schema setup completed successfully.")


# ================================================================================================
# PART B: INITIAL STANDARDIZATION, DEDUPLICATION & QUARANTINE GATE
# ================================================================================================

def standardize_dataframe(df):

    """Standardize text values by removing spaces and converting empty strings to NaN."""

    # Identify all columns containing text data.
    text_columns = df.select_dtypes(include=["object", "string"]).columns

    for column in text_columns:

        # Remove leading and trailing spaces.
        df[column] = df[column].astype("string").str.strip()

        # Convert empty strings into missing values.
        df[column] = df[column].replace("", np.nan)

    # Convert identifiers and categorical columns to uppercase.
    uppercase_columns = [
        "order_id",
        "hcp_id",
        "drug_code",
        "territory",
        "erp_status",
        "override_status"
    ]

    for column in uppercase_columns:

        if column in df.columns:
            df[column] = df[column].str.upper()

    # Standardize HCP names using uppercase.
    if "hcp_name" in df.columns:
        df["hcp_name"] = df["hcp_name"].str.upper()

    return df


def load_input_files():

    """Read the three incoming CSV files into separate DataFrames."""

    logger.info("Reading input CSV files.")

    erp_orders = pd.read_csv(DATA_DIR / "erp_pharmacy_orders.csv")

    drug_master = pd.read_csv(DATA_DIR / "drug_pricing_master.csv")

    field_adjustments = pd.read_csv(DATA_DIR / "field_sales_adjustments.csv")

    logger.info("All three CSV files loaded successfully.")

    return erp_orders, drug_master, field_adjustments


def perform_quarantine(erp_orders, drug_master):

    """Identify invalid ERP orders and separate them into the quarantine DataFrame."""

    logger.info("Starting standardization and quarantine process.")

    # Step 1: Standardize all three relevant DataFrames.
    erp_orders = standardize_dataframe(erp_orders)
    drug_master = standardize_dataframe(drug_master)

    # Step 2: Remove duplicate ERP orders, keeping the last occurrence.
    erp_orders = erp_orders.drop_duplicates(
        subset="order_id",
        keep="last"
    ).copy()

    logger.info(
        "ERP orders after deduplication: %s",
        len(erp_orders)
    )

    # Step 3: Convert vial quantities into numeric values.
    erp_orders["vials_qty"] = pd.to_numeric(
        erp_orders["vials_qty"],
        errors="coerce"
    )

    # Step 4: Prepare the valid drug code list.
    valid_drug_codes = set(
        drug_master["drug_code"].dropna()
    )

    # Step 5: Create a column to store rejection reasons.
    erp_orders["rejection_reason"] = pd.Series(
    index=erp_orders.index,
    dtype="object"
)

    # Rule 1: Reject orders with missing HCP IDs.
    missing_hcp = erp_orders["hcp_id"].isna()

    erp_orders.loc[
        missing_hcp,
        "rejection_reason"
    ] = "Missing mandatory HCP ID"

    # Rule 2: Reject orders with zero, negative or missing vial quantities.
    invalid_quantity = (
        erp_orders["vials_qty"].isna()
        | (erp_orders["vials_qty"] <= 0)
    )

    erp_orders.loc[
        erp_orders["rejection_reason"].isna() & invalid_quantity,
        "rejection_reason"
    ] = "Invalid non-positive vial quantity"

    # Rule 3: Reject orders containing unknown or missing drug codes.
    invalid_drug = ~erp_orders["drug_code"].isin(valid_drug_codes)

    erp_orders.loc[
        erp_orders["rejection_reason"].isna() & invalid_drug,
        "rejection_reason"
    ] = "Unknown or missing drug code"

    # Step 6: Separate rejected orders from valid orders.
    quarantine_df = erp_orders[
        erp_orders["rejection_reason"].notna()
    ].copy()

    valid_orders = erp_orders[
        erp_orders["rejection_reason"].isna()
    ].copy()

    # Step 7: Map rejected records to the quarantine table structure.
    quarantine_df = quarantine_df.rename(
        columns={
            "order_id": "raw_order_id",
            "hcp_id": "raw_hcp_id",
            "drug_code": "raw_drug_code",
            "vials_qty": "raw_vials_qty"
        }
    )

    quarantine_df = quarantine_df[
        [
            "raw_order_id",
            "raw_hcp_id",
            "raw_drug_code",
            "raw_vials_qty",
            "rejection_reason"
        ]
    ]

    logger.info("Quarantine process completed.")
    logger.info("Valid orders: %s", len(valid_orders))
    logger.info("Rejected orders: %s", len(quarantine_df))

    return valid_orders, quarantine_df


# ================================================================================================
# PART C: MULTI-SOURCE ENRICHMENT & BUSINESS RULE TRANSFORMATIONS
# ================================================================================================

def transform_sales_data(valid_orders, drug_master, field_adjustments):

    """Merge data sources, apply business rules and calculate commercial revenue."""

    logger.info("Starting data enrichment and business transformations.")

    # Step 1: Standardize the field sales adjustment data.
    field_adjustments = standardize_dataframe(field_adjustments)

    # Step 2: Remove duplicate field adjustment records.
    field_adjustments = field_adjustments.drop_duplicates(
        subset="order_id",
        keep="last"
    ).copy()

    # Step 3: Merge ERP orders with the drug pricing master.
    merged_df = pd.merge(
        valid_orders,
        drug_master[
            [
                "drug_code",
                "brand_name",
                "therapeutic_area",
                "wac_unit_price",
                "requires_cold_chain"
            ]
        ],
        on="drug_code",
        how="left"
    )

    # Step 4: Merge field sales adjustments using order_id.
    merged_df = pd.merge(
        merged_df,
        field_adjustments[
            [
                "order_id",
                "override_status",
                "override_rebate_pct"
            ]
        ],
        on="order_id",
        how="left"
    )

    # Step 5: Resolve the effective order status.
    merged_df["order_status"] = (
        merged_df["override_status"]
        .combine_first(merged_df["erp_status"])
    )

    # Step 6: Remove cancelled orders.
    merged_df = merged_df[
        merged_df["order_status"] != "CANCELLED"
    ].copy()

    logger.info(
        "Orders remaining after cancelled-order filtering: %s",
        len(merged_df)
    )

    # Step 7: Convert mixed date formats into ISO date format.
    merged_df["order_date"] = pd.to_datetime(
        merged_df["order_date"],
        format="mixed",
        dayfirst=True
    ).dt.strftime("%Y-%m-%d")

    # Step 8: Convert rebate and pricing columns into numeric values.
    merged_df["erp_rebate_pct"] = pd.to_numeric(
        merged_df["erp_rebate_pct"],
        errors="coerce"
    )

    merged_df["override_rebate_pct"] = pd.to_numeric(
        merged_df["override_rebate_pct"],
        errors="coerce"
    )

    merged_df["wac_unit_price"] = pd.to_numeric(
        merged_df["wac_unit_price"],
        errors="raise"
    )

    # Step 9: Resolve the base rebate using override priority.
    base_rebate = (
        merged_df["override_rebate_pct"]
        .combine_first(merged_df["erp_rebate_pct"])
        .fillna(0.0)
    )

    # Step 10: Apply the maximum contractual rebate limit.
    merged_df["applied_rebate_pct"] = np.minimum(
        base_rebate,
        MAX_ALLOWED_REBATE_PCT
    )

    # Step 11: Calculate gross revenue.
    merged_df["gross_amount"] = (
        merged_df["vials_qty"] * merged_df["wac_unit_price"]
    ).round(2)

    # Step 12: Calculate rebate deduction.
    merged_df["rebate_amount"] = (
        merged_df["gross_amount"]
        * merged_df["applied_rebate_pct"]
        / 100.0
    ).round(2)

    # Step 13: Convert cold-chain values into Boolean values.
    merged_df["requires_cold_chain"] = (
        merged_df["requires_cold_chain"]
        .astype(str)
        .str.strip()
        .str.lower()
        .map({"true": True, "false": False})
    )

    # Step 14: Calculate cold-chain handling fees.
    merged_df["cold_chain_fee"] = np.where(
        merged_df["requires_cold_chain"],
        merged_df["vials_qty"] * COLD_CHAIN_SURCHARGE_PER_VIAL,
        0.0
    ).round(2)

    # Step 15: Calculate final net commercial revenue.
    merged_df["final_net_revenue"] = (
        merged_df["gross_amount"]
        - merged_df["rebate_amount"]
        + merged_df["cold_chain_fee"]
    ).round(2)

    # Step 16: Assign revenue tiers based on net revenue.
    merged_df["revenue_tier"] = np.select(
        [
            merged_df["final_net_revenue"] >= PLATINUM_THRESHOLD,
            merged_df["final_net_revenue"] >= GOLD_THRESHOLD
        ],
        [
            "PLATINUM",
            "GOLD"
        ],
        default="STANDARD"
    )

    # Step 17: Select the final output columns in the required order.
    final_columns = [
        "order_id",
        "hcp_id",
        "hcp_name",
        "territory",
        "drug_code",
        "brand_name",
        "therapeutic_area",
        "requires_cold_chain",
        "vials_qty",
        "wac_unit_price",
        "applied_rebate_pct",
        "gross_amount",
        "rebate_amount",
        "cold_chain_fee",
        "final_net_revenue",
        "order_date",
        "order_status",
        "revenue_tier"
    ]

    final_sales_df = merged_df[final_columns].copy()

    logger.info("Sales data transformation completed successfully.")

    return final_sales_df


# ================================================================================================
# PART D: TERRITORY ROLLUP AGGREGATION
# ================================================================================================

def generate_territory_summary(final_sales_df):

    """Generate territory-wise sales and revenue performance metrics."""

    logger.info("Generating territory performance summary.")

    # Step 1: Create a column for cold-chain vial quantities.
    final_sales_df = final_sales_df.copy()

    final_sales_df["cold_chain_vials"] = np.where(
        final_sales_df["requires_cold_chain"],
        final_sales_df["vials_qty"],
        0
    )

    # Step 2: Group records by territory and calculate performance metrics.
    territory_summary = (
        final_sales_df
        .groupby("territory")
        .agg(
            total_valid_orders=("order_id", "count"),

            delivered_orders=(
                "order_status",
                lambda s: (s == "DELIVERED").sum()
            ),

            total_vials_sold=("vials_qty", "sum"),

            cold_chain_vials=("cold_chain_vials", "sum"),

            total_net_revenue=("final_net_revenue", "sum")
        )
        .reset_index()
    )

    # Step 3: Round total revenue to two decimal places.
    territory_summary["total_net_revenue"] = (
        territory_summary["total_net_revenue"].round(2)
    )

    # Step 4: Calculate average revenue per order.
    territory_summary["avg_order_revenue"] = (
        territory_summary["total_net_revenue"]
        / territory_summary["total_valid_orders"]
    ).round(2)

    # Step 5: Sort the summary by territory.
    territory_summary = territory_summary.sort_values(
        by="territory",
        ascending=True
    ).reset_index(drop=True)

    logger.info("Territory performance summary generated.")

    return territory_summary


# ================================================================================================
# PART E: IDEMPOTENT PERSISTENCE & DATABASE LOADING
# ================================================================================================

def save_to_database(
    final_sales_df,
    quarantine_df,
    territory_summary
):

    """Replace existing target-table data and load the latest transformed records."""

    logger.info("Starting database persistence.")

    # Step 1: Open an explicit database transaction.
    with engine.begin() as conn:

        # Step 2: Remove existing records from the three target tables.
        # DELETE is used for SQLite compatibility; PostgreSQL also supports it.
        conn.execute(
            text("DELETE FROM wrangled_specialty_sales")
        )

        conn.execute(
            text("DELETE FROM quarantine_rejected_orders")
        )

        conn.execute(
            text("DELETE FROM territory_performance_summary")
        )

        # Step 3: Load transformed sales records.
        final_sales_df.to_sql(
            name="wrangled_specialty_sales",
            con=conn,
            if_exists="append",
            index=False
        )

        # Step 4: Load rejected records into the quarantine table.
        quarantine_df.to_sql(
            name="quarantine_rejected_orders",
            con=conn,
            if_exists="append",
            index=False
        )

        # Step 5: Load territory performance metrics.
        territory_summary.to_sql(
            name="territory_performance_summary",
            con=conn,
            if_exists="append",
            index=False
        )

    # Step 6: Log the number of records loaded into each table.
    logger.info(
        "Records loaded into wrangled_specialty_sales: %s",
        len(final_sales_df)
    )

    logger.info(
        "Records loaded into quarantine_rejected_orders: %s",
        len(quarantine_df)
    )

    logger.info(
        "Records loaded into territory_performance_summary: %s",
        len(territory_summary)
    )

    logger.info("Database persistence completed successfully.")


# ================================================================================================
# MAIN FUNCTION: EXECUTE ALL FIVE PARTS IN SEQUENCE
# ================================================================================================


def main():

    """Execute the complete pharmaceutical sales data wrangling pipeline."""

    start_time = datetime.now()

    try:

        logger.info(
            "wrangle_pharma_sales started at %s",
            start_time.strftime("%d/%m/%Y %H:%M:%S")
        )

        # STEP 1: Initialize the data wrangling process.
        logger.info("STEP 1: Initializing data wrangling process.")

        # STEP 2: Load configuration and business settings.
        logger.info("STEP 2: Loading configuration and business settings.")
        logger.info("STEP 2 completed successfully.")

        # STEP 3: Configure logging and database connection.
        logger.info("STEP 3: Configuring logging and database connection.")

        # STEP 4: Initialize database tables.
        logger.info("STEP 4: Initializing database tables.")

        setup_database()

        logger.info("STEP 4 completed successfully.")

        # STEP 5: Read the three incoming CSV files.
        logger.info("STEP 5: Reading incoming CSV files.")

        erp_orders, drug_master, field_adjustments = load_input_files()

        logger.info("STEP 5 completed successfully.")

        # STEP 6: Standardize data and remove duplicates.
        logger.info("STEP 6: Standardizing data and removing duplicates.")

        # Standardization and deduplication are performed
        # inside the quarantine processing function.

        # STEP 7: Validate records and quarantine invalid orders.
        logger.info("STEP 7: Validating orders and applying quarantine rules.")

        valid_orders, quarantine_df = perform_quarantine(
            erp_orders,
            drug_master
        )

        logger.info("STEP 6 completed successfully.")
        logger.info("STEP 7 completed successfully.")

        # STEP 8: Enrich data and calculate revenue.
        logger.info("STEP 8: Applying business rules and calculating revenue.")

        final_sales_df = transform_sales_data(
            valid_orders,
            drug_master,
            field_adjustments
        )

        logger.info("STEP 8 completed successfully.")

        # STEP 9: Generate territory performance summary.
        logger.info("STEP 9: Generating territory performance summary.")

        territory_summary = generate_territory_summary(
            final_sales_df
        )

        logger.info("STEP 9 completed successfully.")

        # STEP 10: Load processed records into database tables.
        logger.info("STEP 10: Loading processed records into database.")

        save_to_database(
            final_sales_df,
            quarantine_df,
            territory_summary
        )

        logger.info("STEP 10 completed successfully.")

        # STEP 11: Record execution results.
        logger.info("STEP 11: Recording execution results.")

        logger.info(
            "Total sales records processed: %s",
            len(final_sales_df)
        )

        logger.info(
            "Total quarantined records: %s",
            len(quarantine_df)
        )

        logger.info(
            "Total territory summary records: %s",
            len(territory_summary)
        )

        logger.info("STEP 11 completed successfully.")

        # Log successful completion time.
        end_time = datetime.now()

        logger.info(
            "wrangle_pharma_sales completed at %s",
            end_time.strftime("%d/%m/%Y %H:%M:%S")
        )

        return 0

    except Exception:

        logger.exception("Pharmaceutical sales data wrangling failed.")

        return 1

# ================================================================================================
# SCRIPT EXECUTION ENTRY POINT
# ================================================================================================

if __name__ == "__main__":

    sys.exit(main())
