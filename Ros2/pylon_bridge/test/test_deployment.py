from types import SimpleNamespace as NS
import unittest

from pylon_bridge.deployment import RootSeparation, part_tree, identity


def state(t, rows, vessel="a"):
    return NS(runtime_instance="i", runtime_epoch=f"e{t}", runtime_generation=t, vessel_id=vessel,
              universal_time=t*.02, physics_step=t,
              entries=[NS(kind="part", part=n, parent=p, key=f"type{n}") for n, p in rows])


class TestRootSeparation(unittest.TestCase):
    def setUp(self):
        self.before = state(1, [(1, 0), (2, 1), (3, 2), (4, 1), (5, 4)])
        self.after = state(2, [(5, 4), (1, 0), (4, 1)])
        self.plan = RootSeparation.plan(self.before, 2)
        self.receipt = NS(completed=True, success=True, original_runtime_instance="i",
                          original_runtime_epoch="e1", original_runtime_generation=1,
                          original_vessel_id="a", active_vessel_id="a", result_runtime_generation=2,
                          result_runtime_epoch="e2", resulting_vessel_ids=["b", "a"],
                          id="cut", operation_id="operation", controller_id="c", sequence=16)

    def confirm(self):
        return self.plan.confirm(self.after, self.receipt, operation_id="operation",
                                 actuator_id="cut", controller_id="c", sequence=16)

    def test_exact_tree_despite_reordering(self):
        self.assertEqual(self.confirm(), identity(self.after))
        self.assertEqual(set(dict(self.plan.detached)), {2, 3})
        self.assertEqual(set(dict(self.plan.retained)), {1, 4, 5})

    def test_incomplete_and_cyclic_assembly(self):
        for rows in ([], [(1, 0), (1, 0)], [(1, 0), (2, 0)], [(1, 0), (2, 3)],
                     [(1, 0), (2, 3), (3, 2)], [(1, 1)], [(0, 0)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                part_tree(state(1, rows))
        for cut in (1, 0, 123):
            with self.assertRaises(ValueError):
                RootSeparation.plan(self.before, cut)

    def test_wrong_receipt(self):
        for k, v in dict(completed=False, success=False, original_runtime_instance="other",
                         original_runtime_epoch="e0", original_runtime_generation=3,
                         original_vessel_id="b", active_vessel_id="b", result_runtime_generation=1,
                         result_runtime_epoch="e0", resulting_vessel_ids=["a", "a"],
                         operation_id="op2", id="another", controller_id="d", sequence=12).items():
            old = getattr(self.receipt, k)
            setattr(self.receipt, k, v)
            with self.subTest(field=k), self.assertRaises(ValueError):
                self.confirm()
            setattr(self.receipt, k, old)

    def test_other_child_cannot_reclaim(self):
        self.after.vessel_id = self.receipt.active_vessel_id = "b"
        with self.assertRaises(ValueError):
            self.confirm()

    def test_old_or_foreign_observation(self):
        for k, v in dict(runtime_instance="j", runtime_epoch="e1", runtime_generation=1,
                         universal_time=.02, physics_step=1, vessel_id="").items():
            old = getattr(self.after, k)
            setattr(self.after, k, v)
            with self.subTest(field=k), self.assertRaises(ValueError):
                self.confirm()
            setattr(self.after, k, old)

    def test_retained_ids_and_parents(self):
        for entries in ([(1, 0), (4, 1)], [(1, 0), (4, 1), (5, 1)], [(1, 0), (4, 1), (6, 4)]):
            self.after = state(2, entries)
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                self.confirm()

