import json
import unittest
from types import SimpleNamespace as NS
from pylon_bridge.control_batch import control_batch_command
from pylon_bridge.domain.session import SessionKey
from pylon_bridge.vehicle_packets import actuator_command


class ExtendedBatchTests(unittest.TestCase):
    def setUp(self):
        self.session = SessionKey("i", 1, "e", "v")
        self.wheel = NS(id="wheel", timeout_sec=.2, enabled=True, target_angular_velocity=0.,
                        steering_angle=.2, max_drive_torque=0., drive_mode=1, drive_effort=-12.,
                        explicit_limit=True, brake=0.)
        self.batch = NS(vessel_id="v", controller_id="c", lease_id="l", sequence=99,
                        renew_lease=True, lease_duration_sec=.5, suppress_sas=True,
                        has_flight=False, has_separation=False, engines=[], wheels=[self.wheel],
                        rcs=[NS(id="jet", timeout_sec=.2, enabled=True, thrust_limit=40.)],
                        motors=[NS(id="axis", timeout_sec=.2, enabled=True, mode=2,
                                   velocity=0., position=0., effort=-1.)])

    def test_shared_identity(self):
        data = control_batch_command(self.batch, self.session)
        for name in ("motorJson", "wheelJson", "rcsJson"):
            cmd = json.loads(data[name][0])
            self.assertEqual((cmd["vesselId"], cmd["leaseId"], cmd["sequence"]), ("v", "l", 99))
        self.assertTrue(json.loads(data["wheelJson"][0])["explicitLimit"])
        self.assertTrue(json.loads(data["motorJson"][0])["hasEffort"])

    def test_reject_invalid_limits(self):
        for field, bad in [("brake", -1), ("driveMode", 3), ("driveEffort", float("nan")),
                           ("maxDriveTorque", -1)]:
            with self.assertRaises(ValueError):
                actuator_command("wheel", "a", {field: bad}, 1, "v", "c", "l")

    def test_duplicate(self):
        self.batch.wheels.append(self.wheel)
        with self.assertRaises(ValueError):
            control_batch_command(self.batch, self.session)

    def test_all_or_nothing(self):
        self.batch.motors[0].effort = float("inf")
        with self.assertRaises(ValueError):
            control_batch_command(self.batch, self.session)
