import unittest
from datetime import date
from pathlib import Path

import pandas as pd

from app import (
    APP_DIR,
    adjust_deadline,
    analyze_shipments,
    parse_datetimes,
)


class LateDeliveryReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = pd.read_csv(APP_DIR / "p3_shipments.csv", dtype="string", keep_default_na=False)
        holidays = {
            "PNQ-HADP": {date(2026, 12, 6)},
            "BLR-KORA": {date(2026, 12, 6)},
        }
        cls.data, cls.summary, cls.issues, cls.checks = analyze_shipments(source, holidays)

    def test_source_data_reconciles(self):
        self.assertEqual(self.checks["input_records"], 34)
        self.assertEqual(self.checks["duplicate_id_rows"], 0)
        self.assertEqual(self.checks["missing_delivery_dates"], 13)
        self.assertEqual(self.checks["invalid_nonempty_dates"], 0)
        self.assertEqual(self.checks["due_shipments"], 34)
        self.assertEqual(
            self.checks["due_shipments"],
            self.checks["on_time_shipments"] + self.checks["breached_shipments"],
        )
        totals = self.summary.set_index("Hub")
        self.assertEqual(
            totals[["Shipments due", "Delivered on time", "Shipments breached"]].to_dict("index"),
            {
                "BLR-KORA": {
                    "Shipments due": 12,
                    "Delivered on time": 5,
                    "Shipments breached": 7,
                },
                "BLR-WHFD": {
                    "Shipments due": 12,
                    "Delivered on time": 4,
                    "Shipments breached": 8,
                },
                "PNQ-HADP": {
                    "Shipments due": 10,
                    "Delivered on time": 2,
                    "Shipments breached": 8,
                },
            },
        )
        self.assertAlmostEqual(
            totals.loc["BLR-KORA", "Breach percentage"], 7 / 12 * 100
        )
        self.assertAlmostEqual(
            totals.loc["BLR-WHFD", "Breach percentage"], 8 / 12 * 100
        )
        self.assertAlmostEqual(
            totals.loc["PNQ-HADP", "Breach percentage"], 8 / 10 * 100
        )

    def test_known_shipment_classifications(self):
        statuses = self.data.set_index("shipment_id")["status"]
        self.assertEqual(statuses["SF4100"], "Delivered late")
        self.assertEqual(statuses["SF4101"], "Delivered on time")
        self.assertEqual(statuses["SF4103"], "Delivered on time — inconsistent dates")
        self.assertEqual(statuses["SF4001"], "Undelivered and breached")
        self.assertEqual(statuses["SF4020"], "Delivered late")

    def test_holiday_deadline_moves_forward(self):
        deadline = pd.Timestamp("2026-12-06 23:59:00")
        adjusted = adjust_deadline(deadline, {date(2026, 12, 6)})
        self.assertEqual(adjusted, pd.Timestamp("2026-12-07 23:59:00"))

    def test_source_holidays_are_valid_and_expected(self):
        from app import read_holidays

        holidays, issues = read_holidays(APP_DIR / "p3_holidays.txt")
        self.assertEqual(issues, [])
        self.assertEqual(
            holidays,
            {
                "PNQ-HADP": {date(2026, 12, 6)},
                "BLR-KORA": {date(2026, 12, 6)},
            },
        )

    def test_day_first_date_is_parsed(self):
        parsed = parse_datetimes(pd.Series(["04/12/2026 18:30"]))
        self.assertEqual(parsed.iloc[0], pd.Timestamp("2026-12-04 18:30"))

    def test_delivery_after_cutoff_is_still_undelivered_at_report_date(self):
        row = {
            "shipment_id": "TEST_AFTER_CUTOFF",
            "hub": "TEST-HUB",
            "created_at": "2026-12-01 10:00",
            "promised_by": "2026-12-08 23:59:59",
            "delivered_at": "2026-12-09 00:00:00",
        }
        result, _, _, checks = analyze_shipments(pd.DataFrame([row]), {})
        self.assertEqual(result.iloc[0]["status"], "Undelivered and breached")
        self.assertEqual(checks["breached_shipments"], 1)

    def test_undelivered_before_future_deadline_is_not_due_or_breached(self):
        row = {
            "shipment_id": "TEST_NOT_YET_DUE",
            "hub": "TEST-HUB",
            "created_at": "2026-12-01 10:00",
            "promised_by": "2026-12-09 12:00",
            "delivered_at": "",
        }
        result, _, _, checks = analyze_shipments(pd.DataFrame([row]), {})
        self.assertEqual(result.iloc[0]["status"], "Undelivered but not yet breached")
        self.assertEqual(checks["due_shipments"], 0)
        self.assertEqual(checks["breached_shipments"], 0)

    def test_duplicate_and_invalid_date_rows_are_reported_and_excluded(self):
        rows = [
            {
                "shipment_id": "TEST_DUPLICATE",
                "hub": "TEST-HUB",
                "created_at": "2026-12-01 10:00",
                "promised_by": "2026-12-02 10:00",
                "delivered_at": "",
            },
            {
                "shipment_id": "TEST_DUPLICATE",
                "hub": "TEST-HUB",
                "created_at": "2026-12-01 10:00",
                "promised_by": "2026-12-02 10:00",
                "delivered_at": "",
            },
            {
                "shipment_id": "TEST_BAD_DATE",
                "hub": "TEST-HUB",
                "created_at": "not-a-date",
                "promised_by": "2026-12-02 10:00",
                "delivered_at": "",
            },
        ]
        result, _, issues, checks = analyze_shipments(pd.DataFrame(rows), {})
        self.assertEqual(checks["duplicate_id_rows"], 2)
        self.assertEqual(checks["invalid_nonempty_dates"], 1)
        self.assertEqual(checks["due_shipments"], 2)
        self.assertEqual(checks["breached_shipments"], 2)
        self.assertIn("TEST_DUPLICATE", " ".join(issue["Shipment IDs"] for issue in issues))
        self.assertIn("TEST_BAD_DATE", " ".join(issue["Shipment IDs"] for issue in issues))
        self.assertTrue(result.iloc[:2]["status"].eq("Undelivered and breached").all())
        self.assertEqual(result.iloc[2]["status"], "Excluded — data-quality issue")


if __name__ == "__main__":
    unittest.main()
