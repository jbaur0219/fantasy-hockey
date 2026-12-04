"""A healthy player left in an IR spot gets an in-app alert and one push (user, 2026-12-04: Benson and Carlsson came off
injury and the app said nothing)."""
import unittest
from unittest import mock

import build
import dashboard as DB


def pl(name, slot, inj, out, grp="F", tm=2):
    return {"id": name, "name": name, "slot": slot, "injury": inj, "outlook": out, "group": grp, "team_id": tm}


class IrBack(unittest.TestCase):
    def test_alert_names_distinct_drops(self):
        mine = [pl("Zach Benson", "IR", "ACTIVE", 1.9), pl("Leo Carlsson", "IR", "ACTIVE", 2.3, tm=25),
                pl("Martin Necas", "IR", "OUT", 2.5), pl("Kaapo Kakko", "F", "ACTIVE", 1.3),
                pl("Jiri Kulich", "F", "ACTIVE", 1.4), pl("Mitch Marner", "F", "ACTIVE", 2.2),
                pl("Ian Moore", "D", "ACTIVE", 0.5, grp="D")]
        with mock.patch.object(DB.A, "slot_name", side_effect=lambda s: s), \
             mock.patch.object(DB, "games_on", return_value=True):
            al = DB.ir_back_alerts(mine, 67, {})
        self.assertEqual(len(al), 2)
        self.assertIn("Leo Carlsson is healthy", al[0][1]); self.assertIn("Drop Kaapo Kakko", al[0][1])
        self.assertIn("Zach Benson is healthy", al[1][1]); self.assertIn("Drop Jiri Kulich", al[1][1])
        self.assertNotIn("Necas", " ".join(a[1] for a in al))
        self.assertEqual(al[1][2], {"back": "Zach Benson", "bn": "Zach Benson", "drop": "Jiri Kulich", "dn": "Jiri Kulich"})

    def test_push(self):
        sd = {"mine": [{"id": 7, "n": "Zach Benson", "slot": "IR", "inj": "ACTIVE"},
                       {"id": 8, "n": "Martin Necas", "slot": "IR", "inj": "OUT"}],
              "alerts": [{"k": "bad", "t": "Zach Benson is healthy but still in an IR spot. Drop X."}],
              "gameplan": {"moves": []}}
        out = build.injury_alerts(sd, 0)
        self.assertEqual(list(out), ["back-7"])
        self.assertTrue(out["back-7"]["body"].startswith("Zach Benson is healthy"))


if __name__ == "__main__":
    unittest.main()


class IrSwap(unittest.TestCase):
    def test_injured_starter_swaps_instead_of_a_drop(self):
        mine = [pl("Zach Benson", "IR", "ACTIVE", 1.9), pl("Leo Carlsson", "IR", "ACTIVE", 2.3, tm=25),
                pl("Mark Stone", "F", "OUT", 2.2), pl("Kaapo Kakko", "F", "ACTIVE", 1.3)]
        with mock.patch.object(DB.A, "slot_name", side_effect=lambda s: s), \
             mock.patch.object(DB, "games_on", return_value=True):
            al = DB.ir_back_alerts(mine, 67, {})
        self.assertEqual(al[0][2], {"back": "Leo Carlsson", "bn": "Leo Carlsson", "swap": "Mark Stone", "sn": "Mark Stone"})
        self.assertIn("Swap them: Mark Stone to IR", al[0][1])
        self.assertEqual(al[1][2]["drop"], "Kaapo Kakko")
