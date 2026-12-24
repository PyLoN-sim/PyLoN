"""Validate a historical deployment event separately from its delivery epoch."""
import math
import re


def _text(item, key, limit=128, required=True):
    token = item[key]
    if (not isinstance(token, str) or len(token)>limit or (required and not token)
            or any(ord(c) < 32 for c in token)):
        raise ValueError("invalid event token " + key)
    return token


def _count(value, maximum=2**63, minimum=0):
    if type(value) is not int or not minimum <= value < maximum:
        raise ValueError("invalid event counter")
    return value


def _time(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("invalid event time")
    return float(value)


def deployment_fields(packet):
    event = packet["event"]
    if (not isinstance(event, dict) or event["instance"] != packet["runtimeInstance"] or
            event["observer"] != packet["runtimeVesselId"] or packet["vesselId"] != event["observer"]):
        raise ValueError("foreign deployment observation")
    kind = _text(event, "kind")
    parts = kind in ("initial_parts", "parts_changed")
    operation = kind in ("separation_accepted", "separation_returned",
                         "separation_confirmed", "separation_failed")
    if not (parts or operation or kind in ("lease_acquired", "lease_released", "first_batch")):
        raise ValueError("unknown deployment event")
    generation = _count(event["generation"])
    epoch = _text(event, "epoch")
    delivery = _count(packet["runtimeGeneration"])
    if generation > delivery or (generation == delivery) != (epoch == packet["runtimeEpoch"]):
        raise ValueError("event generation mismatch")
    command = _count(event["commandSequence"])
    controller = _text(event, "controllerId", required=not parts)
    op = _text(event, "operationId", required=operation)
    if (parts and (command or controller)) or (not operation and op) or (not parts and command==0):
        raise ValueError("invalid deployment command correlation")
    run = _text(event, "runId")
    if not re.fullmatch(r"[0-9]{8}T[0-9]{13}Z", run):
        raise ValueError("invalid run token")
    changes = event["changes"]
    if not isinstance(changes, list) or len(changes)>128 or parts != bool(changes):
        raise ValueError("unexpected deployment payload")
    seen = set()
    converted = []
    for item in changes:
        if not isinstance(item, dict) or type(item["present"]) is not bool:
            raise ValueError("invalid part transition")
        part = _count(item["part"], 2**32, 1)
        parent = _count(item["parent"], 2**32)
        previous = _count(item["previousParent"], 2**32)
        old_id = _text(item, "previousVesselId", required=False)
        new_id = _text(item, "vesselId", required=False)
        if (part in seen or part in (parent, previous) or
                (not item["present"] and (parent or new_id)) or
                (kind=="initial_parts" and (previous or old_id or not item["present"]))):
            raise ValueError("inconsistent part transition")
        seen.add(part)
        converted.append(dict(part=part, previous_parent=previous, parent=parent,
                              previous_vessel_id=old_id, vessel_id=new_id, present=item["present"]))
    return dict(runtime_instance=_text(event,"instance"),runtime_epoch=epoch,runtime_generation=generation,
                vessel_id=_text(event,"observer"),run_id=run,event_sequence=_count(event["eventSequence"],minimum=1),
                physics_step=_count(event["physicsStep"]),universal_time=_time(event["universalTime"]),
                realtime=_time(event["realtime"]),kind=kind,controller_id=controller,command_sequence=command,
                operation_id=op,changes=converted)
