"""Read-only reductions of a StructureState in the body FLU frame.

Use only for evaluation or explicit control allocation. This module has no
publisher, simulator connection or lease acquisition side effect.
"""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Effectiveness:
    channels: tuple
    matrix: tuple
    limits_n: tuple
    thrust_n: tuple

    def wrench(self):
        """Resolve the sample's per-transform force estimates into N and N m."""
        return tuple(math.fsum(a*b for a, b in zip(row, self.thrust_n, strict=True))
                     for row in self.matrix)


def _xyz(vector):
    result = vector.x, vector.y, vector.z
    if not all(math.isfinite(x) for x in result):
        raise ValueError("nonfinite geometry")
    return result


def effectiveness(state):
    """6 by N matrix for scalar nozzle thrust in N, with nominal upper bounds.

    Columns are keyed by (kind, persistent part ID, module/transform key).
    These are physical directions, not necessarily independently commandable.
    A multimode engine may expose mutually exclusive directions.
    """
    channels = {}
    for entry in state.entries:
        if entry.kind not in ("engine", "rcs"):
            continue
        key = (entry.kind, entry.part, entry.key)
        if key in channels:
            raise ValueError("duplicate actuator channel")
        x, y, z = _xyz(entry.position)
        a, b, c = _xyz(entry.direction)
        if not math.isclose(math.hypot(a, b, c), 1., abs_tol=1.e-4):
            raise ValueError("non-unit thrust direction")
        if not all(math.isfinite(v) and v >= 0 for v in (entry.limit, entry.value)):
            raise ValueError("invalid thrust")
        column = (a, b, c, y*c-z*b, z*a-x*c, x*b-y*a)
        channels[key] = column, entry.limit, entry.value
    keys = tuple(sorted(channels))
    matrix = tuple(tuple(channels[k][0][i] for k in keys) for i in range(6))
    return Effectiveness(keys, matrix, tuple(channels[k][1] for k in keys),
                         tuple(channels[k][2] for k in keys))


def support_polygon(state, *, environment_only=True):
    """CCW wheel contact hull in body XY metres. Fewer than 3 points means no area.

    This is a body-plane projection and excludes legs and non-wheel contacts.
    """
    points = sorted({_xyz(e.position)[:2] for e in state.entries
                     if e.kind == "wheel_contact" and (not environment_only or e.key == "0")})

    def cross(a, b, c):
        return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])

    def chain(sequence):
        path = []
        for p in sequence:
            while len(path) >= 2 and cross(path[-2], path[-1], p) <= 0:
                path.pop()
            path.append(p)
        return path

    if len(points) <= 2:
        return tuple(points)
    return tuple(chain(points)[:-1] + chain(reversed(points))[:-1])


@dataclass(frozen=True)
class ResourceDelta:
    retained_drop: float
    removed: float
    added: float


def resource_delta(before, after, *, separation=None):
    """Account by (part, resource). A positive retained drop is a net decrease.

    Require a matching completed receipt for any epoch change. Reject restores,
    reversed time, unexplained topology changes and unrelated instances. A loss
    with a removed tank is its last sampled amount, not a flow measurement.
    """
    if (not before.runtime_instance or before.runtime_instance != after.runtime_instance
            or not after.physics_step > before.physics_step
            or not after.universal_time > before.universal_time):
        raise ValueError("unrelated or unordered structure samples")
    old = before.runtime_epoch, before.runtime_generation, before.vessel_id
    new = after.runtime_epoch, after.runtime_generation, after.vessel_id
    if old != new:
        r = separation
        if not (r and r.completed and r.success and r.original_runtime_instance == before.runtime_instance
                and (r.original_runtime_epoch, r.original_runtime_generation, r.original_vessel_id) == old
                and (r.result_runtime_epoch, r.result_runtime_generation, r.active_vessel_id) == new
                and after.vessel_id in r.resulting_vessel_ids and after.runtime_generation > before.runtime_generation):
            raise ValueError("missing or unrelated separation receipt")

    def inventory(sample):
        result = {}
        for e in sample.entries:
            if e.kind != "resource":
                continue
            key = e.part, e.key
            if key in result or not math.isfinite(e.value) or e.value < 0:
                raise ValueError("invalid resource inventory")
            result[key] = e.value
        return result

    left, right = inventory(before), inventory(after)
    if old == new and left.keys() != right.keys():
        raise ValueError("resource membership changed without topology event")
    if old != new and not left.keys() & right.keys() and (left or right):
        # A split may leave a dry vehicle. Validate any retained part identity.
        parts = {e.part for e in before.entries if e.kind == "part"}
        if not parts.intersection(e.part for e in after.entries if e.kind == "part"):
            raise ValueError("no retained part")
    result = {}
    for name in sorted({k[1] for k in left.keys() | right.keys()}):
        common = math.fsum(left[k] - right[k] for k in left.keys() & right.keys() if k[1] == name)
        removed = math.fsum(left[k] for k in left.keys() - right.keys() if k[1] == name)
        added = math.fsum(right[k] for k in right.keys() - left.keys() if k[1] == name)
        result[name] = ResourceDelta(common, removed, added)
    return result


class ContactWindow:
    """Suppress duplicates of recent UDP contact reports after ROS publication."""
    def __init__(self, capacity=2048):
        if capacity < 1:
            raise ValueError("contact window capacity")
        self.capacity = capacity
        self._seen = {}

    def publish_once(self, instance, epoch, sequence, publish, message):
        if not instance or not epoch or type(sequence) is not int or not 0 < sequence < 2**64:
            raise ValueError("invalid contact identity")
        key = instance, epoch, sequence
        if key in self._seen:
            return False
        publish(message)
        self._seen[key] = True
        if len(self._seen) > self.capacity:
            del self._seen[next(iter(self._seen))]
        return True


@dataclass(frozen=True)
class RigidbodyStatus:
    root_part: int
    bodies: int
    sleeping: int
    kinematic: int
    root_sleeping: bool
    root_kinematic: bool


def rigidbody_status(state):
    """Unity sleep and kinematic counts from a single StructureState.

    A missing root body or an older plugin yields None. The two counts can
    overlap. This diagnostic is neither proof of support nor a control input.
    """
    items = [e for e in state.entries if e.kind == "rigidbody_status"]
    if not items:
        return None
    fields = {e.key:e for e in items}
    if len(items)!=4 or set(fields)!={"sleeping","kinematic","root_sleeping","root_kinematic"}:
        raise ValueError("incomplete or duplicate rigidbody status")
    count = fields["sleeping"].limit
    root = items[0].part
    if (not root or not math.isfinite(count) or not 1 <= count <= 2**31-1 or count != int(count)):
        raise ValueError("invalid rigidbody count or root")
    for k, e in fields.items():
        limit = 1 if k.startswith("root_") else count
        if (e.part != root or e.limit != limit or not 0 <= e.value <= limit or e.value != int(e.value)):
            raise ValueError("invalid rigidbody status")
    for k in ("sleeping","kinematic"):
        if not 0 <= fields[k].value - fields["root_"+k].value <= count - 1:
            raise ValueError("inconsistent root state")
    return RigidbodyStatus(root, int(count), int(fields["sleeping"].value),
                           int(fields["kinematic"].value), bool(fields["root_sleeping"].value),
                           bool(fields["root_kinematic"].value))
