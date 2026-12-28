"""A shop dispatches one order, survives a restart, then collects payment."""
import atexit
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from launcher import gateway
from launcher.desk import Desk
from launcher.policy import Policy


class ShopDay(unittest.TestCase):
    def setUp(self):
        company = tempfile.TemporaryDirectory()
        self.addCleanup(company.cleanup)
        self.home = Path(company.name).resolve()
        profiles = patch.object(gateway, "PROFILES", self.home / "profiles")
        profiles.start()
        self.addCleanup(profiles.stop)
        self.desk = Desk(self.home, Policy(True), list, None)
        self.addCleanup(self.close)
        self.desk.start({"name": "Parts shop", "currency": "USD", "tax": "0"})

    def close(self):
        self.desk.close()
        atexit.unregister(self.desk.close)

    def preview(self, operation, **args):
        change = {"name": operation, "arguments": args}
        shown = self.desk.post("/api/desk/do", {"changes": [change]})
        self.assertEqual(shown["changes"][0]["name"], operation)
        return shown["id"]

    def decide(self, ticket, yes=True):
        return self.desk.post("/api/desk/confirm", {"id": ticket, "yes": yes})

    def state(self):
        return self.desk.get("/api/desk")

    def test_one_shipment_and_one_payment(self):
        self.decide(self.preview("add_customer", name="North Works"))
        self.decide(self.preview("add_product", name="Seal", price="12.50", stock=5))
        self.decide(self.preview("create_order", customer=1, lines=[{"product": 1, "quantity": 3}]))
        rejected = self.preview("ship_order", order=1)
        self.decide(rejected, False)
        with self.assertRaisesRegex(ValueError, "already"):
            self.decide(rejected)
        self.assertEqual(self.state()["products"][0]["stock"], 5)

        shipment = self.preview("ship_order", order=1)
        self.decide(shipment)
        with self.assertRaisesRegex(ValueError, "already"):
            self.decide(shipment)
        pending = self.preview("create_invoice", order=1)
        self.close()
        self.desk = Desk(self.home, Policy(True), list, None)
        with self.assertRaisesRegex(ValueError, "already"):
            self.decide(pending)
        reopened = self.state()
        self.assertEqual(reopened["orders"][0]["status"], "shipped")
        self.assertEqual(reopened["products"][0]["stock"], 2)
        self.assertEqual(reopened["invoices"], [])

        self.decide(self.preview("create_invoice", order=1))
        self.assertEqual(self.state()["customers"][0]["owes"], 3750)
        payment = self.preview("mark_paid", invoice=1)
        self.decide(payment)
        with self.assertRaisesRegex(ValueError, "already"):
            self.decide(payment)
        final = self.state()
        self.assertEqual(final["customers"][0]["owes"], 0)
        self.assertEqual([i["status"] for i in final["invoices"]], ["paid"])
