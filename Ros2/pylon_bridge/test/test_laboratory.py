from types import SimpleNamespace as NS
import unittest

from pylon_bridge.laboratory import effectiveness, support_polygon, resource_delta, ResourceDelta


def point(x, y, z=0.):
    return NS(x=x, y=y, z=z)


def row(kind, key, part, value=0., limit=0., p=(0., 0.), d=(0., 0., 1.)):
    return NS(kind=kind, key=key, part=part, value=value, limit=limit,
              position=point(*p), direction=point(*d))


def state(entries, t=1, epoch="e", generation=1):
    return NS(runtime_instance="run", runtime_epoch=epoch, runtime_generation=generation,
              physics_step=t, universal_time=t * .02, vessel_id="retained", entries=entries)


def receipt():
    return NS(completed=True, success=True, original_runtime_instance="run",
              original_runtime_epoch="e", original_runtime_generation=1, original_vessel_id="retained",
              result_runtime_epoch="new", result_runtime_generation=2, active_vessel_id="retained",
              resulting_vessel_ids=["retained", "departed"])


class LaboratoryTests(unittest.TestCase):
    def test_nominal_and_applied(self):
        s = state([row("rcs", "1/0", 4, 2., 5., (0., 0., 3.), (1., 0., 0.)),
                   row("engine", "0/0", 7, 5., 15., (1., 2.))])
        m = effectiveness(s)
        self.assertEqual(m.limits_n, (15., 5.))
        self.assertEqual(m.wrench(), (2., 0., 5., 10., 1., 0.))
        self.assertEqual(len(m.matrix), 6)
        self.assertEqual(effectiveness(state([])).wrench(), (0.,) * 6)

    def test_channel_identity_and_direction(self):
        e = row("engine", "1/0", 1)
        with self.assertRaises(ValueError):
            effectiveness(state([e, e]))
        for d in ((0., 0., 0.), (1., float("nan"), 0.)):
            with self.assertRaises(ValueError):
                effectiveness(state([row("rcs", "2/0", 2, d=d)]))

    def test_degenerate_hull(self):
        s = state([row("wheel_contact", "0", i, p=(i, 0)) for i in range(4)])
        self.assertEqual(support_polygon(s), ((0, 0), (3, 0)))
        s.entries.append(row("wheel_contact", "56", 4, p=(0, 1)))
        self.assertEqual(len(support_polygon(s)), 2)
        self.assertEqual(support_polygon(s, environment_only=False), ((0, 0), (3, 0), (0, 1)))

    def test_hull_order(self):
        s = state([row("wheel_contact", "0", i, p=p) for i, p in
                   enumerate([(0,1), (1,1), (0,0), (1,0), (.5,.5), (1,0)])])
        self.assertEqual(support_polygon(s), ((0,0), (1,0), (1,1), (0,1)))

    def test_tank_not_counted_as_expenditure(self):
        a = state([row("resource","Fuel",1,10), row("resource","Fuel",2,100)])
        b = state([row("resource","Fuel",1,8)], 2, "new", 2)
        self.assertEqual(resource_delta(a,b,separation=receipt()), {"Fuel":ResourceDelta(2.,100.,0.)})
        with self.assertRaises(ValueError):
            resource_delta(a,b)
        other = receipt()
        other.original_runtime_instance = "elsewhere"
        with self.assertRaises(ValueError):
            resource_delta(a,b,separation=other)

    def test_discontinuity(self):
        a = state([row("resource","Power",1,4)])
        b = state([row("resource","Power",1,6)], 2)
        self.assertEqual(resource_delta(a,b)["Power"].retained_drop, -2.)
        with self.assertRaises(ValueError):
            resource_delta(b,a)
        b.entries.clear()
        with self.assertRaises(ValueError):
            resource_delta(a,b)
        b.runtime_instance = "other"
        with self.assertRaises(ValueError):
            resource_delta(a,b)


class ContactWindowTests(unittest.TestCase):
    def test_retry_and_session_change(self):
        from pylon_bridge.laboratory import ContactWindow
        w = ContactWindow(2)
        out = []
        for inst, epoch, seq in [("a","x",2), ("a","x",1), ("a","x",2), ("a","y",2), ("b","y",2)]:
            w.publish_once(inst, epoch, seq, out.append, (inst, epoch, seq))
        self.assertEqual(out, [("a","x",2), ("a","x",1), ("a","y",2), ("b","y",2)])
        self.assertEqual(len(w._seen), 2)

    def test_publish_failure_can_retry(self):
        from pylon_bridge.laboratory import ContactWindow
        w = ContactWindow()
        out = []
        with self.assertRaises(RuntimeError):
            w.publish_once("i", "e", 42, lambda m: self._fail(), "event")
        self.assertTrue(w.publish_once("i", "e", 42, out.append, "event"))
        with self.assertRaises(ValueError):
            w.publish_once("i", "e", 0, out.append, "invalid")
        self.assertEqual(out, ["event"])

    def _fail(self):
        raise RuntimeError("publisher unavailable")
