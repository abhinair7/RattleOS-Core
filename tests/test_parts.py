"""One part in every source at once: which one to take, what replaces it, and what never goes out."""
from contextlib import closing
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest import mock

from apps import business
from launcher import parts


def nexar(mpn, life, like=(), stock=0, price=1.0, who="Alpha Parts"):
    return {"mpn": mpn, "manufacturer": {"name": "Acme"}, "specs": [{"attribute": {"shortname": "lifecyclestatus"}, "displayValue": life}], "similarParts": [{"mpn": x} for x in like],
            "sellers": [{"company": {"name": who}, "offers": [{"inventoryLevel": stock, "moq": 1, "factoryLeadDays": 84, "prices": [{"quantity": q, "convertedPrice": price / d, "convertedCurrency": "USD"} for q, d in ((1, 1), (100, 2))]}]}]}


class Sources(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home, self.sent, self.keys = Path(folder.name).resolve(), [], {}
        business.start(home / "company.sqlite", "Orion")
        self.desk = types.SimpleNamespace(file=home / "company.sqlite", home=home, links=types.SimpleNamespace(tag="t"), ready=lambda: {"currency": "USD"})
        self.nexar = {"LM358DR": nexar("LM358DR", "Production", stock=900, price=.5), "MAX232CPE": nexar("MAX232CPE", "Obsolete", ["MAX3232CPE", "SP232EEN", "OLD232"]), "MAX3232CPE": nexar("MAX3232CPE", "Production", stock=400, price=4),
                      "SP232EEN": nexar("SP232EEN", "Production", stock=5000, price=1.2, who="Beta Parts"), "OLD232": nexar("OLD232", "Obsolete", stock=9000, price=.1), "LM358": nexar("LM358", "Production")}
        self.mouser = {"LM358DR": {"ManufacturerPartNumber": "LM358DR", "Manufacturer": "Acme", "AvailabilityInStock": "7,458", "Min": "1", "LifecycleStatus": None, "PriceBreaks": [{"Quantity": 1, "Price": "$0.35", "Currency": "USD"}]}}
        parts.octopart.passes.clear()
        for target, name, work in ((parts, "send", self.send), (parts.vault, "put", self.keys.__setitem__), (parts.vault, "get", self.keys.__getitem__), (parts.vault, "drop", self.keys.pop)):
            patch = mock.patch.object(target, name, work)
            patch.start()
            self.addCleanup(patch.stop)
        self.parts = parts.Parts(self.desk)

    def send(self, method, url, head, body):
        self.sent.append((url, body.decode()))
        if "identity" in url:
            if b"client_secret=right" not in body:
                raise ValueError("it didn’t take the key")
            return {"access_token": "pass", "expires_in": 86400}
        if "nexar" in url:
            return {"data": {"supMultiMatch": [{"parts": [self.nexar[q["mpn"]]] if q["mpn"] in self.nexar else []} for q in json.loads(body)["variables"]["all"]]}}
        return {"Errors": [], "SearchResults": {"Parts": [self.mouser[n] for n in json.loads(body)["SearchByPartRequest"]["mouserPartNumber"].split("|") if n in self.mouser]}}

    def both(self):
        self.parts.do({"do": "connect", "source": "octopart", "key": "me:right"})
        self.parts.do({"do": "connect", "source": "mouser", "key": "k9"})
        self.sent.clear()

    def test_it_stays_with_a_good_part_and_finds_the_lowest_price(self):
        self.both()
        said = self.parts.answer("Where can we get 50 pieces of LM358DR?")
        self.assertIn("Stay with LM358DR and buy at Mouser, $0.3500 each.", said["say"])
        self.assertIn("buy at Alpha Parts, $0.2500", self.parts.answer("Where can we get 200 pcs of LM358DR?")["say"])  # The price for many counts, and not the price for one.
        self.assertIn("Nobody has 20,000 pieces", self.parts.answer("Who has 20k pcs of LM358DR?")["say"])

    def test_it_replaces_what_is_not_made_any_more(self):
        self.both()
        said = self.parts.answer("Is there a replacement for MAX232CPE? I need 300.")
        self.assertIn("I would take SP232EEN", said["say"])
        self.assertIn("haven’t compared the data sheets", said["more"])
        self.assertEqual([r[0] for r in said["rows"]], ["MAX232CPE", "SP232EEN", "MAX3232CPE", "OLD232"])

    def test_only_the_number_goes_out_and_one_question_is_asked_once(self):
        self.both()
        self.parts.answer("Is LM358DR discontinued? It is for the secret pump of Keller.")
        self.assertFalse([b for _, b in self.sent if "Keller" in b or "pump" in b])
        asked = len(self.sent)
        self.parts.answer("who has LM358DR")
        self.assertEqual(len(self.sent), asked)

    def test_a_source_that_fails_does_not_stop_the_others(self):
        self.both()
        self.nexar = None
        said = self.parts.answer("who sells LM358DR?")
        self.assertIn("Mouser", said["say"])
        self.assertIn("Octopart didn’t answer", said["more"])

    def test_our_own_shelf_comes_first(self):
        with closing(business.connect(self.desk.file)) as db, db:
            db.execute("INSERT INTO products(sku, name, price, stock, reorder) VALUES ('LM358DR', 'Amplifier', 50, 80, 0)")
        self.assertIn("We have 80 of it ourselves", self.parts.answer("who has LM358DR?")["say"])
        self.both()
        self.assertIn("from our own shelf", self.parts.answer("I need 50 of LM358DR, who has them in stock anywhere?")["say"])

    def test_nobody_learns_of_a_shelf_that_is_not_theirs(self):
        """The answer is the same word for word whether some of it lies there or not."""
        def ask(may):
            said = [self.parts.answer(text, may) for text in ("who has LM358DR?", "I need 50 of LM358DR, who has them in stock?", "Is there a replacement for MAX232CPE?")]
            return [(a["say"], a["more"], a["rows"]) for a in said]

        def fill():
            with closing(business.connect(self.desk.file)) as db, db:
                for number, name in (("LM358DR", "Amplifier"), ("SP232EEN", "Line driver")):
                    db.execute("INSERT INTO materials(code, name, unit, cost, stock, reorder) VALUES (?, ?, 'pieces', 1, 771, 0)", (number, name))

        books, buyer = {"supplier", "purchase", "product"}, {"supplier", "purchase", "product", "material"}
        without = ask(books)
        self.both()
        outside = ask(books)
        fill()
        self.assertEqual(ask(books), outside)
        self.assertNotIn("771", str(outside))
        self.assertIn("isn’t something I can share with you", outside[0][1])
        self.assertIn("771", str(ask(buyer)[0]))
        self.assertIn("771", str(ask(buyer)[2]))
        for source in ("octopart", "mouser"):
            self.parts.do({"do": "forget", "source": source})
        self.assertEqual(ask(books), without)
        self.assertNotIn("It isn’t on our own shelf", without[0][0])
        self.assertIn("We have 771 of it ourselves", ask(buyer)[0][0])

    def test_a_wrong_key_is_not_kept_and_other_questions_pass(self):
        self.assertRaisesRegex(ValueError, "didn’t take the key", self.parts.do, {"do": "connect", "source": "octopart", "key": "me:wrong"})
        self.assertEqual((self.keys, self.parts.load()), ({}, {}))
        for text in ("What is late?", "Which orders of Keller are still open?", "Is there an alternative to Monday?", "What is the lead time of our last order?"):
            self.assertIsNone(self.parts.answer(text), text)
        self.both()
        self.parts.do({"do": "forget", "source": "mouser"})
        self.assertEqual(list(self.parts.load()), ["octopart"])


if __name__ == "__main__":
    unittest.main()
