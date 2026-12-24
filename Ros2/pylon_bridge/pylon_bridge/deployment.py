"""Validate the retained side of one physical cut before seeking a fresh lease.

This module is ROS-independent and has no side effects. It verifies the component
containing the old root. It never guesses which of several children to control.
"""
from dataclasses import dataclass
import math
from .domain.session import SessionKey


def identity(msg):
    fields = (msg.runtime_instance, msg.runtime_epoch, msg.vessel_id)
    if (not all(isinstance(s, str) and s for s in fields)
            or type(msg.runtime_generation) is not int
            or not 0 <= msg.runtime_generation < 2**64):
        raise ValueError("missing assembly identity")
    return SessionKey(fields[0], msg.runtime_generation, fields[1], fields[2])


def part_tree(state):
    """Map persistent IDs to (parent ID, part name) in a single rooted inventory."""
    nodes = {}
    children = {}
    for entry in state.entries:
        if entry.kind != "part":
            continue
        if (type(entry.part) is not int or not 0 < entry.part < 2**32 or entry.part in nodes
                or type(entry.parent) is not int or not 0 <= entry.parent < 2**32
                or not isinstance(entry.key, str) or not entry.key):
            raise ValueError("invalid part record")
        nodes[entry.part] = (entry.parent, entry.key)
        children.setdefault(entry.parent, []).append(entry.part)
    if len(children.get(0, ())) != 1 or len(_descendants(children, 0)) != len(nodes) + 1:
        raise ValueError("incomplete or disconnected part tree")
    return nodes


def _descendants(children, root):
    members = set()
    pending = [root]
    while pending:
        node = pending.pop()
        if node in members:
            raise ValueError("part cycle")
        members.add(node)
        pending.extend(children.get(node, ()))
    return members


@dataclass(frozen=True)
class RootSeparation:
    """Precommit to an exact parent edge and its complete retained component."""
    origin: SessionKey
    step: int
    ut: float
    cut: int
    retained: tuple
    detached: tuple

    @classmethod
    def plan(cls, state, cut):
        key = identity(state)
        nodes = part_tree(state)
        if type(cut) is not int or cut not in nodes or nodes[cut][0] == 0:
            raise ValueError("cut must be a child in this assembly")
        if not math.isfinite(state.universal_time) or state.physics_step < 0:
            raise ValueError("invalid assembly stamp")
        children = {}
        for node, (parent, _) in nodes.items():
            children.setdefault(parent, []).append(node)
        removed = _descendants(children, cut)
        return cls(key, state.physics_step, state.universal_time, cut,
                   tuple(sorted((k, v) for k, v in nodes.items() if k not in removed)),
                   tuple(sorted((k, v) for k, v in nodes.items() if k in removed)))

    def confirm(self, state, receipt, *, operation_id, actuator_id, controller_id, sequence):
        """Return the new session key only if the very same vessel retains the root.

        The caller must still check telemetry age, physics progression, active
        lifecycle and authority. No previous controller lease survives a cut.
        """
        target = identity(state)
        if (not all(isinstance(t, str) and t for t in (operation_id, actuator_id, controller_id))
                or type(sequence) is not int or not 0 < sequence < 2**63
                or not receipt.completed or not receipt.success
                or (receipt.operation_id, receipt.id, receipt.controller_id, receipt.sequence)
                != (operation_id, actuator_id, controller_id, sequence)):
            raise ValueError("unverified separation operation")
        source = SessionKey(receipt.original_runtime_instance, receipt.original_runtime_generation,
                            receipt.original_runtime_epoch, receipt.original_vessel_id)
        result = SessionKey(source.instance, receipt.result_runtime_generation,
                            receipt.result_runtime_epoch, receipt.active_vessel_id)
        children = tuple(receipt.resulting_vessel_ids)
        if (source != self.origin or result != target or source.vessel != target.vessel
                or source.generation >= target.generation or source.epoch == target.epoch
                or len(children) != 2 or len(set(children)) != 2 or not all(children)
                or target.vessel not in children or not math.isfinite(state.universal_time)
                or state.physics_step <= self.step or state.universal_time <= self.ut):
            raise ValueError("unrelated or stale separation result")
        if part_tree(state) != dict(self.retained):
            raise ValueError("retained assembly differs from the plan")
        return target
