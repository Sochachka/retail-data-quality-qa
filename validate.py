"""Validate exported tables from the Online Retail analytics project."""

import argparse
import csv
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.request import urlopen

TABLES = {
    "source": {"archive_sha256", "input_rows", "first_invoice", "last_invoice"},
    "audit": {"period", "kind", "line_count", "missing_customer_lines"},
    "monthly_sales": {"month", "gross_gbp", "credit_gbp", "net_gbp", "sale_invoices", "anonymous_gross_gbp"},
    "country_sales": {"country", "gross_gbp", "credit_gbp"},
    "retention": {"cohort", "month", "month_index", "cohort_size", "active_buyers", "retention_rate"},
    "product_credits": {"product_code", "gross_gbp", "credit_gbp", "credit_to_gross"},
}
BASE_URL = "https://raw.githubusercontent.com/Sochachka/online-retail-sql-analytics/e86a065855ffbb1bf9cf4d4e5810b877ef77db2c/results/"


def load_reports(directory=None):
    reports = {}
    for name in TABLES:
        filename = f"{name}.csv"
        if directory is None:
            with urlopen(BASE_URL + filename, timeout=30) as response:
                body = response.read().decode("utf-8-sig")
        else:
            body = (directory / filename).read_text(encoding="utf-8-sig")
        reports[name] = list(csv.DictReader(body.splitlines()))
    return reports


def month_index(value):
    stamp = date.fromisoformat(value + "-01")
    return stamp.year * 12 + stamp.month


def validate(reports):
    failures = []

    def require(rule, condition, message):
        if not condition:
            failures.append(f"{rule} {message}")

    for table, columns in TABLES.items():
        rows = reports.get(table, [])
        require("DQ-01", bool(rows) and all(columns.issubset(row) for row in rows), f"Invalid schema: {table}")
    if failures:
        return failures

    source = reports["source"]
    require("DQ-02", len(source) == 1, "Expected exactly one source row")
    source = source[0]
    audit = reports["audit"]
    require("DQ-02", bool(re.fullmatch(r"[a-f0-9]{64}", source["archive_sha256"])), "Invalid archive SHA-256")
    require("DQ-02", sum(int(row["line_count"]) for row in audit) == int(source["input_rows"]),
            "Audit row count differs from source")
    require("DQ-02", all(0 <= int(row["missing_customer_lines"]) <= int(row["line_count"]) for row in audit),
            "Invalid missing-customer count")
    monthly = reports["monthly_sales"]
    months = {row["month"] for row in monthly}
    expected_months = {"2010-12", *(f"2011-{month:02d}" for month in range(1, 12))}
    require("DQ-03", months == expected_months and len(monthly) == len(expected_months),
            "Expected one row for each of the 12 complete months")
    for row in monthly:
        gross, credit, net = (Decimal(row[field]) for field in ("gross_gbp", "credit_gbp", "net_gbp"))
        anonymous = Decimal(row["anonymous_gross_gbp"])
        require("DQ-04", gross >= 0 and credit >= 0 and gross - credit == net and 0 <= anonymous <= gross
                and int(row["sale_invoices"]) > 0, f"Inconsistent monthly totals for {row['month']}")
    for column in ("gross_gbp", "credit_gbp"):
        month_total = sum(Decimal(row[column]) for row in monthly)
        country_total = sum(Decimal(row[column]) for row in reports["country_sales"])
        require("DQ-05", month_total == country_total, f"Country aggregation differs for {column}")

    by_cohort = defaultdict(list)
    retention = reports["retention"]
    for row in retention:
        by_cohort[row["cohort"]].append(row)
    require("DQ-06", set(by_cohort) == expected_months, "Unexpected cohort keys")
    for cohort, rows in by_cohort.items():
        cohort_start = month_index(cohort)
        expected = {month for month in expected_months if month_index(month) >= cohort_start}
        require("DQ-06", {row["month"] for row in rows} == expected and len(rows) == len(expected),
                f"Invalid observed calendar for {cohort}")
        require("DQ-06", len({row["cohort_size"] for row in rows}) == 1, f"Changing cohort size for {cohort}")
        for row in rows:
            months_since_start = month_index(row["month"]) - cohort_start
            active, size = int(row["active_buyers"]), int(row["cohort_size"])
            rate = Decimal(row["retention_rate"])
            valid_rate = size > 0 and abs(Decimal(active) / size - rate) <= Decimal("0.0000000051")
            require("DQ-07", months_since_start == int(row["month_index"]) and 0 <= active <= size
                    and valid_rate and (months_since_start != 0 or active == size),
                    f"Invalid retention at {cohort}/{row['month']}")

    products = reports["product_credits"]
    require("DQ-08", len({row["product_code"] for row in products}) == len(products), "Duplicate product code")
    for row in products:
        gross, credit, ratio = (Decimal(row[field]) for field in ("gross_gbp", "credit_gbp", "credit_to_gross"))
        require("DQ-08", gross >= 1000 and credit > 0 and
                abs(credit / gross - ratio) <= Decimal("0.0000000051"), f"Invalid SKU ratio: {row['product_code']}")
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, help="Local report folder. Defaults to the pinned GitHub export.")
    args = parser.parse_args()
    try:
        failures = validate(load_reports(args.results))
    except (OSError, ValueError, ArithmeticError, TypeError) as error:
        failures = [f"Invalid input: {error}"]
    print("\n".join(failures) if failures else "PASS: DQ-01 through DQ-08")
    raise SystemExit(1 if failures else 0)


if __name__ == "__main__":
    main()
