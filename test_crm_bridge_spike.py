import unittest
from tools.crm_bridge_spike import Spike

A = ("demo-alpha", "demo-owner", "supervisor")
B = ("demo-beta", "demo-owner", "supervisor")
OTHER = ("demo-alpha", "demo-other", "operator")


def request(**changes):
    return dict(dict(request_id="demo-one", username="@Synthetic_Test", name="Synthetic Person",
                     direction="tours", product="demo-trip", stage="working",
                     outcome="interested", due="2030-01-01",
                     expected_contact_version=None, expected_deal_version=None), **changes)


class BridgeSpikeTests(unittest.TestCase):
    def setUp(self):
        self.spike = Spike()
        self.addCleanup(self.spike.db.close)

    def test_create_without_telegram_id_and_readback(self):
        r = self.spike.record(A, request())
        c = self.spike.read(A, "synthetic_test")
        self.assertEqual(c["contact_id"], r["contact_id"])
        self.assertEqual(c["permission"], "unknown")
        self.assertEqual(c["deals"][0]["id"], r["deal_id"])
        self.assertEqual(c["deals"][0]["due"], "2030-01-01")

    def test_retry_and_conflicting_reuse(self):
        r = self.spike.record(A, request())
        self.assertEqual(self.spike.record(A, request(username="synthetic_test")), r)
        with self.assertRaises(ValueError):
            self.spike.record(A, request(stage="offered"))
        self.assertEqual(self.spike.db.execute("SELECT COUNT(*) FROM interaction").fetchone()[0], 1)

    def test_update_and_stale_version(self):
        self.spike.record(A, request())
        r = self.spike.record(A, request(request_id="demo-two", expected_contact_version=1,
                                          expected_deal_version=1, stage="awaiting_payment"))
        self.assertEqual(r["deal_version"], 2)
        with self.assertRaises(ValueError):
            self.spike.record(A, request(request_id="demo-three", expected_contact_version=2,
                                          expected_deal_version=1))
        self.assertEqual(self.spike.read(A,"synthetic_test")["deals"][0]["stage"], "awaiting_payment")

    def test_new_request_does_not_duplicate(self):
        self.spike.record(A, request())
        with self.assertRaises(ValueError):
            self.spike.record(A, request(request_id="demo-two"))
        self.assertEqual(len(self.spike.read(A, "synthetic_test")["deals"]), 1)

    def test_identity_conflict_requires_review(self):
        self.spike.record(A, request())
        with self.assertRaises(ValueError):
            self.spike.record(A, request(request_id="demo-two", name="Synthetic Other",
                                          expected_contact_version=1, expected_deal_version=1))

    def test_scope_and_roles(self):
        self.spike.record(A, request())
        self.assertIsNone(self.spike.read(B, "synthetic_test"))
        with self.assertRaises(PermissionError):
            self.spike.read(OTHER,"synthetic_test")
        with self.assertRaises(PermissionError):
            self.spike.record(OTHER,request())
        b = self.spike.record(B, request())
        self.assertNotEqual(b["contact_id"], self.spike.read(A,"synthetic_test")["contact_id"])

    def test_rollback_new_contact_if_deal_version_invalid(self):
        with self.assertRaises(ValueError):
            self.spike.record(A,request(expected_deal_version=1))
        self.assertIsNone(self.spike.read(A,"synthetic_test"))
        self.assertEqual(self.spike.db.execute("SELECT COUNT(*) FROM receipt").fetchone()[0], 0)

    def test_refusal_cancels_all_due_and_blocks_new_followup(self):
        self.spike.record(A, request())
        self.spike.record(A, request(request_id="demo-two", direction="books", product="demo-book",
                                     expected_contact_version=1))
        r = self.spike.record(A, request(request_id="demo-three", expected_contact_version=2,
                                          expected_deal_version=1, outcome="opt_out", stage="deferred"))
        self.assertEqual(r["permission"], "declined")
        c = self.spike.read(A,"synthetic_test")
        self.assertTrue(all(d["due"] is None for d in c["deals"]))
        with self.assertRaises(PermissionError):
            self.spike.record(A, request(request_id="demo-four", expected_contact_version=3,
                                          expected_deal_version=2))

    def test_product_decline_is_not_global_opt_out(self):
        r = self.spike.record(A, request(outcome="product_declined", stage="deferred", due=None))
        self.assertEqual(r["permission"], "unknown")
        self.assertEqual(r["stage"], "deferred")
        self.spike.record(A, request(request_id="demo-two", product="demo-other",
                                     expected_contact_version=1))
        self.assertEqual(len(self.spike.read(A,"synthetic_test")["deals"]), 2)

    def test_reject_invalid_fields_and_non_synthetic_identity(self):
        for changes in ({"actor":"demo-owner"}, {"username":"ordinary_user"},
                        {"due":"2030-02-31"}, {"expected_contact_version":False},
                        {"stage":"won"}, {"outcome":"permission_granted"}):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    self.spike.record(A, request(**changes))

    def test_all_current_directions(self):
        from core import DEAL_DIRECTIONS
        from tools.crm_bridge_spike import DIRECTIONS
        self.assertEqual(set(DIRECTIONS), set(DEAL_DIRECTIONS))


if __name__ == "__main__":
    unittest.main()
