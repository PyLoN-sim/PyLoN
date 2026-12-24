"""Bounded opt-in KSP laboratory observations. No command path."""
import math
from ..laboratory import ContactWindow
from ..deployment_packets import deployment_fields
from rclpy.qos import DurabilityPolicy, QoSProfile
from pylon_interfaces.msg import StructureEntry, StructureState, PartContact, DeploymentEvent, PartTransition


def number(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("nonfinite sample")
    return result


def unsigned(value, bits=32):
    v = int(value)
    if not 0 <= v < 2**bits:
        raise ValueError("counter out of bounds")
    return v


def vector(target, values):
    target.x, target.y, target.z = map(number, values)


def decode(packet):
    if packet['vesselId'] != packet['runtimeVesselId']:
        raise ValueError("inactive lab observation")
    if packet["type"] == "pylon_deployment":
        fields = deployment_fields(packet)
        fields["changes"] = [PartTransition(**item) for item in fields["changes"]]
        return DeploymentEvent(**fields)
    rows = packet['rows']
    if not isinstance(rows, list) or not rows or len(rows) > 1024 or not all(isinstance(r, str) for r in rows):
        raise ValueError("invalid lab rows")
    if packet['type'] == 'pylon_structure':
        msg = StructureState(vessel_id=packet['vesselId'])
        for row in rows:
            kind, part, parent, key, x, y, z, a, b, c, value, limit = row.split('\t')
            entry = StructureEntry(kind=kind, part=unsigned(part), parent=unsigned(parent), key=key,
                                   value=number(value), limit=number(limit))
            vector(entry.position, (x, y, z))
            vector(entry.direction, (a, b, c))
            msg.entries.append(entry)
    elif packet['type'] == 'pylon_contact' and len(rows) == 1:
        fields = rows[0].split('\t')
        if len(fields) != 19:
            raise ValueError("invalid contact")
        msg = PartContact(vessel_id=fields[8], peer_vessel_id=fields[9], part=unsigned(fields[2]),
                          peer=unsigned(fields[3]), phase=fields[1], kind=fields[10],
                          relative_speed=number(fields[6]), count=unsigned(fields[7]), impulse=number(fields[17]))
        vector(msg.position, fields[11:14])
        vector(msg.normal, fields[14:17])
    else:
        raise ValueError("invalid lab packet type")
    msg.runtime_instance = packet['runtimeInstance']
    msg.runtime_epoch = packet['runtimeEpoch']
    msg.runtime_generation = unsigned(packet['runtimeGeneration'], 64)
    msg.physics_step = unsigned(packet['physicsStep'], 64)
    msg.universal_time = number(packet['universalTime'])
    return msg


class LabService:
    def __init__(self, bridge):
        self.bridge = bridge
        self.outputs = {}
        self.seen = ContactWindow()
        self.timeline = ContactWindow()
        if bridge.ground_truth_enabled:
            for key, cls in [('structure', StructureState), ('contact', PartContact),
                             ('deployment', DeploymentEvent)]:
                # A fixture may already have touched down before its logger joins.
                qos = (QoSProfile(depth=128, durability=DurabilityPolicy.TRANSIENT_LOCAL)
                       if cls in (PartContact, DeploymentEvent) else 10)
                self.outputs['pylon_'+key] = bridge.create_publisher(cls, bridge.topic_prefix+'/lab/'+key, qos)

    def publish(self, packet):
        if not self.outputs:
            return
        try:
            m = decode(packet)
            m.header.frame_id = 'base_link'
            m.header.stamp = self.bridge.flight.stamp_for_universal_time(m.universal_time)
            if packet["type"] == "pylon_deployment":
                self.timeline.publish_once(m.runtime_instance, m.run_id, m.event_sequence,
                                           self.outputs[packet["type"]].publish, m)
            elif packet['type'] == 'pylon_contact' and 'contactSequence' in packet:
                seq = unsigned(packet['contactSequence'], 64)
                self.seen.publish_once(m.runtime_instance, m.runtime_epoch, seq, self.outputs[packet['type']].publish, m)
            else:
                self.outputs[packet['type']].publish(m)
        except (KeyError, ValueError, TypeError, OverflowError, AssertionError) as exc:
            self.bridge.get_logger().warning(f'Invalid lab sample: {exc}')
