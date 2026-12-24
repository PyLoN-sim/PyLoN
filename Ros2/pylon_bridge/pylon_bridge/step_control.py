"""One explicit lab transaction bound to the next paused simulator step."""
import math

from .control_batch import control_batch_command
from .domain.session import SessionKey


def step_command(message, session):
    b = message.command
    if (session is None or not session.vessel or
            session != SessionKey(message.runtime_instance, message.runtime_generation,
                                  message.runtime_epoch, b.vessel_id)):
        raise ValueError("step requires the current flight identity")
    if not 0 < message.target_step < 2**63 or not (
            math.isfinite(message.observed_realtime) and message.observed_realtime > 0):
        raise ValueError("invalid step request")
    if b.has_separation or not b.renew_lease or not .3 <= b.lease_duration_sec <= 10.:
        raise ValueError("steps require renewal and cannot separate parts")
    commands = [*b.engines, *b.wheels, *b.rcs, *b.motors]
    if b.has_flight:
        commands.append(b.flight)
    if not commands or any(not .2 <= cmd.timeout_sec <= 1. for cmd in commands):
        raise ValueError("step requires outputs with watchdogs in [0.2, 1] seconds")
    packet = control_batch_command(b, session)
    # A different type keeps older plugins from accepting this as an
    # unscheduled ordinary batch.
    return dict(packet, type="pylon_step_batch", targetStep=message.target_step,
                observedRealtime=message.observed_realtime)


def step_fields(packet):
    session = SessionKey.from_packet(packet)
    if (packet.get("type") != "pylon_step_result" or session.generation >= 2**64
            or not session.vessel or session.vessel != packet["vesselId"]):
        raise ValueError("invalid step observation")
    for name in ("controllerId", "reason"):
        if not isinstance(packet[name], str) or not packet[name]:
            raise ValueError("missing step result field")
    for name in ("sequence", "targetStep", "beforeStep", "physicsStep"):
        if type(packet[name]) is not int or not 0 <= packet[name] < 2**63:
            raise ValueError("invalid result counter")
    if min(packet["sequence"], packet["targetStep"]) < 1:
        raise ValueError("missing command identity")
    for name in ("beforeTime", "universalTime", "elapsedWallSec"):
        if type(packet[name]) not in (int,float) or not math.isfinite(packet[name]) or packet[name] < 0:
            raise ValueError("invalid result time")
    if (type(packet["dispatched"]) is not bool or type(packet["completed"]) is not bool
            or (packet["completed"] != (packet["reason"] == "advanced"))):
        raise ValueError("invalid result status")
    if packet["completed"] and not (packet["dispatched"] and
            packet["beforeStep"]+1 == packet["targetStep"] == packet["physicsStep"] and
            packet["universalTime"] > packet["beforeTime"]):
        raise ValueError("inconsistent step confirmation")
    return dict(runtime_instance=session.instance, runtime_generation=session.generation,
                runtime_epoch=session.epoch, vessel_id=session.vessel, controller_id=packet["controllerId"],
                sequence=packet["sequence"], target_step=packet["targetStep"],
                before_step=packet["beforeStep"], physics_step=packet["physicsStep"],
                before_time=float(packet["beforeTime"]), universal_time=float(packet["universalTime"]),
                elapsed_wall_sec=float(packet["elapsedWallSec"]), dispatched=packet["dispatched"],
                completed=packet["completed"], reason=packet["reason"])
