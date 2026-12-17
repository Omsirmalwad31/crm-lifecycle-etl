import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.pipeline import (
    clean_amount,
    clean_country,
    clean_email,
    clean_phone,
    classify_and_route,
    parse_date,
)


class CleaningTests(unittest.TestCase):
    def test_mixed_dates(self):
        self.assertEqual(parse_date("2026-11-16"), date(2026, 11, 16))
        self.assertEqual(parse_date("16/11/2026"), date(2026, 11, 16))
        self.assertEqual(parse_date("16-Nov-2026"), date(2026, 11, 16))
        self.assertIsNone(parse_date("not-a-date"))

    def test_email_phone_country_and_amount(self):
        self.assertEqual(clean_email("  PERSON@Example.COM "), "person@example.com")
        self.assertIsNone(clean_email("person@"))
        self.assertEqual(clean_phone("+91 9877834855"), "+919877834855")
        self.assertIsNone(clean_phone("12345"))
        self.assertEqual(clean_country("United States"), "US")
        self.assertEqual(clean_country("IN"), "IN")
        self.assertEqual(clean_amount("$60,000"), 60000.0)
        self.assertIsNone(clean_amount("unknown"))


class RoutingTests(unittest.TestCase):
    def make_lead(self, lead_id="L1", status="New", company_size=None):
        return {
            "lead_id": lead_id,
            "company_size": company_size,
            "lead_status": status,
        }

    def test_high_ticket_takes_service_priority(self):
        lead = self.make_lead(status="Qualified", company_size=5000)
        route = classify_and_route(
            [lead],
            [],
            [{"lead_id": "L1", "stage": "Negotiation", "amount": 100000}],
            [{"lead_id": "L1", "order_id": "O1", "contract_end_date": "2027-11-16"}],
            [{"lead_id": "L1", "status": "Open", "severity": "High"}],
            date(2026, 11, 16),
        )[0]
        self.assertEqual(route["team"], "Service")
        self.assertEqual(route["priority"], "P1")
        self.assertEqual(route["lifecycle_stage"], "Service")

    def test_renewal_window_routes_to_renewals(self):
        route = classify_and_route(
            [self.make_lead()],
            [],
            [],
            [{"lead_id": "L1", "contract_end_date": "2027-01-15"}],
            [],
            date(2026, 11, 16),
        )[0]
        self.assertEqual(route["team"], "Renewals")
        self.assertEqual(route["lifecycle_stage"], "Renewal")

    def test_sql_threshold_and_enterprise_routing(self):
        route = classify_and_route(
            [self.make_lead(status="Qualified", company_size=500)],
            [{"lead_id": "L1", "activity_type": "demo_request"}],
            [],
            [],
            [],
            date(2026, 11, 16),
        )[0]
        self.assertEqual(route["lifecycle_stage"], "SQL")
        self.assertEqual(route["team"], "Inside Sales")

    def test_closed_lost_is_reactivation(self):
        route = classify_and_route(
            [self.make_lead(status="Lost")],
            [],
            [{"lead_id": "L1", "stage": "Closed Lost", "amount": 1000}],
            [],
            [],
            date(2026, 11, 16),
        )[0]
        self.assertEqual(route["lifecycle_stage"], "Lost")
        self.assertEqual(route["team"], "Reactivation")


if __name__ == "__main__":
    unittest.main()
