"""How Mello designs something large: the arithmetic is right, what can't be done is said, and nothing else is taken for a design."""
import unittest

from launcher import design, experts, ground


class Design(unittest.TestCase):
    def test_a_database_moves_while_it_works(self):
        a = design.answer("Design the move of our 40 TB Oracle database from our own data center to AWS with less than 1 hour of downtime. Our line is 500 Mbit/s.")
        self.assertIn("40 TB take 9.3 days", a["more"])  # 40e12 * 8 / (500e6 * 0.8) seconds.
        rows = dict(a["rows"])
        self.assertIn("RDS for Oracle", rows["Goes to"])
        self.assertIn("14 days", rows["Mind"])  # The old one has to keep its logs longer than the copy takes.
        self.assertTrue(rows["Way back"] and rows["Turned down"] and rows["First step"])

    def test_no_downtime_at_all_isnt_promised(self):
        a = design.answer("We need to migrate a 3 TB MySQL database to Google Cloud over a 1 Gbit/s line with no downtime")
        self.assertIn("read and not write", a["more"])
        self.assertIn("Cloud SQL for MySQL", dict(a["rows"])["Goes to"])
        self.assertIn("didn\u2019t say how long", design.answer("Our legacy SQL Server runs payroll on one machine. Design how we move it to Azure.")["more"])

    def test_what_a_line_cant_do_is_said(self):
        a = design.answer("We have 200 TB of old files on a NAS and a 1 Gbit/s line. How do we get them into S3 within two weeks?")
        self.assertIn("can\u2019t do it: it takes 23 days, and you have 14 days", a["say"])
        self.assertIn("1.7 Gbit/s", a["more"])
        self.assertIn("no new customers", str(a["rows"]))  # AWS's own disks aren't to be had any more.
        self.assertIn("Send it over your line", design.answer("How do we get 5 TB of files from our NAS into S3 within a week over 1 Gbit/s?")["say"])

    def test_a_shop_gets_what_its_hours_ask_for(self):
        ask = "Design an architecture on AWS for a web shop with 20,000 users at the same time that must be back within {} and lose at most {} of data."
        self.assertIn("small copy of everything", design.answer(ask.format("15 minutes", "1 minute"))["say"])
        self.assertIn("two regions at once", design.answer(ask.format("30 seconds", "1 second"))["say"])
        self.assertIn("anew from them", design.answer(ask.format("2 days", "1 day"))["say"])
        more = design.answer(ask.format("15 minutes", "1 minute"))["more"]
        self.assertIn("2,000 requests a second", more)
        self.assertIn("10, and 15 over three zones", more)

    def test_the_other_kinds(self):
        for text, words in {
            "How should we set up 60 AWS accounts for 5 departments so that nobody can turn off logging?": "what they have to obey",
            "Design a multi-tenant SaaS on AWS where tenants must never see each other's data.": "the database itself keeps them apart",
            "Move our COBOL programs on the mainframe to the cloud. Where do we start?": "one piece out at a time",
            "Design a system that answers questions from 2 million documents, where people may only see what they have rights for.": "rights in the search itself",
            "Design an agent that reads claims, checks them against policies and writes into our claims system, under HIPAA.": "not a free agent",
            "Our data is spread over Snowflake, S3 and an old Oracle. Design how you get at all of it without copying everything.": "Leave it where it is",
        }.items():
            self.assertIn(words, design.answer(text)["say"], text)
        self.assertIn("41 GB", design.answer("Design a system that answers questions from 2 million documents")["more"])  # 10 million pieces of 1,024 numbers of 4 bytes.
        self.assertIn("149 cases", design.answer("Design an agent that reads claims and writes into our system")["more"])  # 0.98 ** 149 is just under 0.05.
        self.assertLess(.98 ** 149, .05)
        self.assertGreater(.98 ** 148, .05)

    def test_it_says_what_it_cant_open_itself(self):
        self.assertIn("None of these can I open", design.answer("Our data is spread over Snowflake and S3. Design how to use it all together.")["more"])

    def test_the_same_words_give_the_same_design(self):
        text = "Design the move of our 40 TB Oracle database to AWS over 500 Mbit/s"
        self.assertEqual(design.answer(text), design.answer(text))

    def test_what_isnt_a_design_goes_on_as_before(self):
        for text in ("Who owes us money?", "Design a logo for our shop", "Design a part of 80 by 40 mm", "What is S3?", "Move the meeting to Friday", "Send the order to Brandt", "Build an agent for a dental office", "Which database in AWS should we use?",
                     "Copy the file to my desktop", "How do we set up a new customer?", "Get Halcyon into the call at 3"):
            self.assertIsNone(design.answer(text), text)


class LongCases(unittest.TestCase):
    def test_a_long_case_finds_its_notes(self):
        text = "Our company runs its billing program in one region on several machines behind a load balancer, with an Aurora database. The auditors now ask that we can go on in another region if the first one is lost, within half an hour, and that no more than a few seconds of payments are missing. We also have a replica for reports. What should we set up?"
        self.assertGreater(len(text), 300)
        self.assertIn("Aurora", [n.split(":")[0] for n in ground.notes(text)])
        text = "We have forty accounts in one organization. Developers in the production accounts can switch off CloudTrail and open security groups to the whole internet. The security team wants that this can't happen at all, that somebody is told when it is tried, and that new accounts have it from the first day. They do not want to change each account by hand."
        self.assertIn("Organizations and control policies", [n.split(":")[0] for n in ground.notes(text)])

    def test_each_cloud_answers_for_itself(self):
        for text, title in {"How do I set up access in Azure?": "Rights in Azure", "How do I load data into BigQuery?": "Loading into BigQuery", "How do I set up access in Google Cloud?": "Rights in Google Cloud", "How do I connect to Redshift?": "Redshift"}.items():
            self.assertEqual(experts.knows(text)[1], title)

    def test_a_cloud_note_waits_until_a_cloud_is_meant(self):
        titles = set(experts.all_()["compute"]["cloud"])
        self.assertLessEqual(titles, {n.split(":")[0] for n in experts.all_()["compute"]["notes"]})
        for text in ("How long should a pilot be?", "How long do we keep inspection records?", "What is our lead time for titanium?", "How often do we replace spindle filters?", "Which guardrails do we have?", "The spare key is with Ms. Anand at the front desk. Who has it?"):
            found = experts.knows(text)
            self.assertNotIn(found and found[1], titles, text)
            self.assertFalse({n.split(":")[0] for _, _, n in experts.near(text, 3)} & titles, text)


if __name__ == "__main__":
    unittest.main()
