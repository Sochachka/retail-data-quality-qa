import copy
import os
import unittest
from pathlib import Path

from validate import load_reports, validate


class RetailReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = os.getenv("RETAIL_QA_RESULTS")
        default = Path(__file__).resolve().parents[1] / "retail-analytics" / "results"
        cls.reports = load_reports(Path(env) if env else default if default.is_dir() else None)

    def test_published_data(self):
        self.assertEqual(validate(self.reports), [])

    def test_bad_monthly_net(self):
        altered = copy.deepcopy(self.reports)
        altered["monthly_sales"][0]["net_gbp"] = "0.00"
        self.assertTrue(any(error.startswith("DQ-04 ") for error in validate(altered)))

    def test_missing_month(self):
        altered = copy.deepcopy(self.reports)
        altered["monthly_sales"].pop()
        self.assertTrue(any(error.startswith("DQ-03 ") for error in validate(altered)))

    def test_country_not_reconciled(self):
        altered = copy.deepcopy(self.reports)
        altered["country_sales"][0]["gross_gbp"] = "0.00"
        self.assertTrue(any(error.startswith("DQ-05 ") for error in validate(altered)))

    def test_invalid_cohort_size(self):
        altered = copy.deepcopy(self.reports)
        altered["retention"][0]["active_buyers"] = "999999"
        self.assertTrue(any(error.startswith("DQ-07 ") for error in validate(altered)))

    def test_wrong_credit_ratio(self):
        altered = copy.deepcopy(self.reports)
        altered["product_credits"][0]["credit_to_gross"] = "0.00"
        self.assertTrue(any(error.startswith("DQ-08 ") for error in validate(altered)))
