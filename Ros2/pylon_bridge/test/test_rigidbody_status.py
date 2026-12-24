from types import SimpleNamespace as NS

import pytest
from pylon_bridge.laboratory import RigidbodyStatus, rigidbody_status


def rows():
    return [NS(kind="rigidbody_status", part=3, key=k, value=v, limit=n)
            for k, v, n in [("sleeping",2,3), ("kinematic",1,3),
                            ("root_sleeping",1,1), ("root_kinematic",0,1)]]


def test_only_present_body_counts():
    assert rigidbody_status(NS(entries=[])) is None
    assert rigidbody_status(NS(entries=rows())) == RigidbodyStatus(3,3,2,1,True,False)


@pytest.mark.parametrize("change", [
    lambda r:r.pop(), lambda r:r.append(r[0]),
    lambda r:setattr(r[0],"value",0), lambda r:setattr(r[1],"value",3),
    lambda r:setattr(r[1],"value",.5), lambda r:setattr(r[2],"part",4),
    lambda r:setattr(r[0],"limit",float("nan")), lambda r:setattr(r[1],"limit",5),
])
def test_reject_partial_or_contradictory_counters(change):
    entries = rows()
    change(entries)
    with pytest.raises(ValueError):
        rigidbody_status(NS(entries=entries))
