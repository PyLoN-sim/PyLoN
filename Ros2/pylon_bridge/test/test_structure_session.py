"""The publisher announces a new epoch first. The receiver must still fail closed."""
from pylon_bridge.application.runtime import BridgeRuntime
from pylon_bridge.domain.session import SessionKey
from pylon_bridge.protocol import encode_datagram

BEFORE = SessionKey("ksp", 1, "original", "rover")
AFTER = SessionKey("ksp", 2, "detached", "rover")


def packet(session,kind,frame=125):
    return encode_datagram(dict(type=kind, version=1, **session.fields(), vesselId=session.vessel,
                                observationSequence=frame, universalTime=52., available=True))


def test_earlier_structure_cannot_advance_generation():
    host = BridgeRuntime()
    host.receive(packet(BEFORE,"pylon_session"),1.)
    assert host.receive(packet(AFTER,"pylon_structure"),1.01) is None
    assert host.session.key == BEFORE


def test_accept_new_epoch_in_same_frame_and_reject_old_motion():
    host = BridgeRuntime()
    host.receive(packet(BEFORE,"pylon_session"),1.)
    assert host.receive(packet(AFTER,"pylon_session"),1.01).session_changed
    sample = host.receive(packet(AFTER,"pylon_structure"),1.02)
    assert not sample.session_changed and sample.packet["runtimeEpoch"] == AFTER.epoch
    for kind in ("pylon_session","pylon_structure","pylon_control_snapshot"):
        assert host.receive(packet(BEFORE,kind,126),1.03) is None
    assert host.session.key == AFTER
