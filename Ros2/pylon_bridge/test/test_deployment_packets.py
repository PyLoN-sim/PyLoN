from copy import deepcopy
import unittest

from pylon_bridge.deployment_packets import deployment_fields
from pylon_bridge.laboratory import ContactWindow


class DeploymentPackets(unittest.TestCase):
    def setUp(self):
        self.entry = dict(instance="ksp", epoch="before", generation=7, observer="v", kind="separation_accepted",
                          eventSequence=6, physicsStep=238, universalTime=51.2, realtime=1.234,
                          runId="20261224T1234561234567Z", controllerId="c", operationId="cut",
                          commandSequence=90, changes=[])
        self.packet = dict(type="pylon_deployment", runtimeInstance="ksp", runtimeEpoch="after",
                           runtimeGeneration=8, vesselId="v", runtimeVesselId="v", event=self.entry)

    def test_delivery_does_not_rewrite_event_epoch(self):
        data = deployment_fields(self.packet)
        self.assertEqual(("before",7,238,51.2),tuple(data[k] for k in
                         ("runtime_epoch","runtime_generation","physics_step","universal_time")))

    def test_identity(self):
        for k,v in (("runtimeInstance","x"),("runtimeEpoch","before"),("runtimeGeneration",5),
                    ("vesselId","child"),("runtimeVesselId","child")):
            with self.assertRaises(ValueError):
                deployment_fields({**self.packet,k:v})

    def test_current_delivery(self):
        self.packet.update(runtimeGeneration=7, runtimeEpoch="before")
        self.assertEqual(deployment_fields(self.packet)["controller_id"],"c")
        self.entry.update(kind="lease_released",operationId="")
        self.assertEqual(deployment_fields(self.packet)["command_sequence"],90)

    def test_original_and_detached_part(self):
        r = dict(part=4294967295, previousParent=0, parent=2, previousVesselId="", vesselId="v", present=True)
        self.entry.update(kind="initial_parts", controllerId="", operationId="", commandSequence=0, changes=[r])
        self.assertEqual(deployment_fields(self.packet)["changes"][0]["part"], 4294967295)
        self.entry.update(kind="parts_changed")
        r.update(previousParent=2,parent=0,previousVesselId="v",vesselId="child")
        self.assertEqual(deployment_fields(self.packet)["changes"][0]["vessel_id"],"child")
        r.update(previousParent=0,previousVesselId="child",vesselId="",present=False)
        self.assertFalse(deployment_fields(self.packet)["changes"][0]["present"])

    def test_invalid_changes(self):
        r = dict(part=1, previousParent=0, parent=2, previousVesselId="", vesselId="v", present=True)
        self.entry.update(kind="initial_parts", controllerId="", operationId="", commandSequence=0)
        for changes in ([],[r,r],[r]*129,[dict(r,present=False)],[dict(r,part=2)],[dict(r,part=0)],
                        [dict(r,previousVesselId="v")],[dict(r,part=True)],[dict(r,parent=2**32)]):
            with self.assertRaises(ValueError):
                self.entry.update(changes=changes)
                deployment_fields(self.packet)

    def test_invalid_event(self):
        for key,v in (("universalTime",float("nan")),("realtime",-1),("eventSequence",True),
                      ("eventSequence",0),("kind","unknown"),("operationId",""),("commandSequence",0),
                      ("changes",[{}]),("physicsStep",-1),("runId","file"),("controllerId","a\nb")):
            p = deepcopy(self.packet)
            p["event"][key] = v
            with self.assertRaises(ValueError):
                deployment_fields(p)

    def test_deduplication_uses_run_even_if_vessel_repeated(self):
        seen = ContactWindow()
        sent = []
        for run in ("20261224T1234561234567Z","20261224T1234561234567Z","20261224T1234562234567Z"):
            self.entry["runId"] = run
            m = deployment_fields(self.packet)
            seen.publish_once(m["runtime_instance"],m["run_id"],m["event_sequence"],sent.append,m)
        self.assertEqual(len(sent),2)
