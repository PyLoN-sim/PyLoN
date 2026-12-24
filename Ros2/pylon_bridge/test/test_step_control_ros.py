"""Typed paused-step control and measurement integrity."""
from dataclasses import replace
import unittest

from pylon_interfaces.msg import ControlBatch, WheelCommand, StepBatch, StepResult, SimulatorTiming
from rclpy.serialization import serialize_message, deserialize_message

from pylon_bridge.application.runtime import BridgeRuntime
from pylon_bridge.domain.session import SessionKey
from pylon_bridge.protocol import decode_datagram
from pylon_bridge.simulator_packets import SimulatorObservation, timing_fields
from pylon_bridge.step_control import step_command, step_fields


class StepTests(unittest.TestCase):
    def setUp(self):
        self.key = SessionKey("process", 13, "epoch", "rover")
        self.batch = ControlBatch(vessel_id="rover", controller_id="drive", lease_id="owned",
                                  sequence=3, renew_lease=True, lease_duration_sec=1.)
        self.batch.wheels = [WheelCommand(id="wheel", brake=1., timeout_sec=.3)]
        self.msg = StepBatch(runtime_instance="process", runtime_epoch="epoch", runtime_generation=13,
                             target_step=123, observed_realtime=17., command=self.batch)
        self.reply = dict(type="pylon_step_result", version=1, **self.key.fields(), vesselId="rover",
                          controllerId="drive", sequence=3, beforeStep=122, targetStep=123, physicsStep=123,
                          beforeTime=500., universalTime=500.02, elapsedWallSec=.023, dispatched=True,
                          completed=True, reason="advanced")

    def test_scheduled_datagram_uses_a_distinct_type(self):
        runtime = BridgeRuntime()
        runtime.observe_session(dict(type="pylon_session",version=1,**self.key.fields(),
                                     available=True,universalTime=500.,vesselId="rover"),9.)
        cmd = deserialize_message(serialize_message(self.msg), StepBatch)
        wire = decode_datagram(runtime.encode_command(step_command(cmd, self.key),9.1,1.))
        self.assertEqual((wire["type"],wire["targetStep"],wire["observedRealtime"]),
                         ("pylon_step_batch",123,17.))
        self.assertEqual(wire["runtimeEpoch"],self.key.epoch)
        self.assertEqual(len(wire["wheelJson"]),1)

    def test_session_is_never_retargeted(self):
        for k in (None,replace(self.key, instance="other"),replace(self.key, generation=14),
                  replace(self.key, vessel="other"),replace(self.key, epoch="new")):
            with self.assertRaises(ValueError):
                step_command(self.msg,k)

    def test_invalid_step_and_untrusted_clock(self):
        for k,v in [("observed_realtime",float("nan")),("observed_realtime",0.),
                    ("target_step",2**63),("target_step",0)]:
            x = deserialize_message(serialize_message(self.msg),StepBatch)
            setattr(x,k,v)
            with self.assertRaises(ValueError):
                step_command(x,self.key)

    def test_no_staging_or_empty_step(self):
        for k,v in [("has_separation",True),("renew_lease",False),("wheels",[]),("lease_duration_sec",.25)]:
            x = deserialize_message(serialize_message(self.msg),StepBatch)
            setattr(x.command,k,v)
            with self.assertRaises(ValueError):
                step_command(x,self.key)

    def test_watchdog_lower_bound(self):
        self.msg.command.wheels[0].timeout_sec=.08
        with self.assertRaises(ValueError):
            step_command(self.msg,self.key)

    def test_confirmation_and_rejection(self):
        ok = StepResult(**step_fields(self.reply))
        self.assertEqual(ok,deserialize_message(serialize_message(ok),StepResult))
        denied = StepResult(**step_fields(dict(self.reply,completed=False,dispatched=False,
                                               reason="not_next_step",physicsStep=122,universalTime=500.)))
        self.assertFalse(denied.dispatched or denied.completed)

    def test_reject_inconsistent_acks(self):
        for k,v in [("physicsStep",124),("targetStep",124),("elapsedWallSec",float("inf")),
                    ("sequence",True),("universalTime",499.),("dispatched",False),("reason","lost_lease"),
                    ("controllerId",""),("vesselId","wrong")]:
            with self.assertRaises(ValueError):
                step_fields(dict(self.reply,**{k:v}))


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.a = SimulatorObservation("v","i","e",2,10,50.,5.,1.,False,False,False,True,
                                      physics_step=7,managed_bytes=4500)
        self.b = replace(self.a,observation_sequence=16,physics_step=12,universal_time=50.1,
                         realtime_since_startup=5.2,managed_bytes=5600)

    def test_counter_gap_and_rate(self):
        t = SimulatorTiming(**timing_fields(self.a,self.b,10,13))
        self.assertEqual(t,deserialize_message(serialize_message(t),SimulatorTiming))
        self.assertAlmostEqual(t.real_time_factor,.5)
        self.assertEqual((t.delta_steps,t.delta_frames,t.missing_heartbeats),(5,6,2))
        self.assertTrue(t.heartbeat_counter_valid)

    def test_no_interpolation_between_loads_or_after_stalls(self):
        for m in (None, self.b, replace(self.a,runtime_epoch="other"),replace(self.a,communication_alive=False),
                  replace(self.a,physics_step=15),replace(self.a,realtime_since_startup=5.2)):
            self.assertIsNone(timing_fields(m,self.b))

    def test_paused_clock_and_legacy_heartbeat(self):
        t = timing_fields(self.a, replace(self.b,universal_time=50.,physics_step=7,paused=True))
        self.assertEqual(t["real_time_factor"],0.)
        self.assertFalse(t["heartbeat_counter_valid"])
