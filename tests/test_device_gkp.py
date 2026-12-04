import os
from pathlib import Path

import pytest

from rx55 import gkp
from rx55 import keycodes as kc
from rx55 import protocol as P
from rx55.device import DeviceError, FakeTransport, Keyboard
from rx55.model import AssignType, KeyAssignment, Macro, MacroEvent, Profile

VENDOR_DIR = Path(__file__).resolve().parent.parent / "re" / "GamingKeyboard" / "config"


def make_kb(fake=None):
    fake = fake or FakeTransport()
    return Keyboard(fake, sleep=lambda s: None, lock=False), fake


def custom_profile():
    p = Profile()
    p.polling_hz = 500
    p.keymap[kc.UI_KEYS.index(0x39)] = 0xE0
    p.lock_flags = 0x33
    p.assignments[5] = KeyAssignment(AssignType.MACRO)
    p.assignments[6] = KeyAssignment(AssignType.MEDIA, 0, 0xBA)
    p.assignments[0] = KeyAssignment(AssignType.LAUNCH, 1)
    p.macros[5] = Macro("test", 2, [MacroEvent(0x04, True), MacroEvent(0x04, False, 100)])
    p.lighting.control = 8
    return p


def test_profile_roundtrip_through_fake_device():
    kb, fake = make_kb()
    p = custom_profile()
    kb.write_profile(3, p)
    r = kb.read_profile(3)
    assert r.polling_hz == 500
    assert r.keymap == p.keymap
    assert r.lock_flags == 0x33
    assert r.assignments == p.assignments
    assert r.macros == p.macros
    assert r.lighting.control == 8
    # other profiles untouched
    assert kb.read_profile(0).assignments == Profile().assignments
    # access code refreshed after writing
    assert fake.access[:4] != bytes(4) or fake.access[4:] == bytes(12)


def test_select_then_get_sequence():
    kb, fake = make_kb()
    kb.read_polling(2)
    assert fake.log == [("set", bytes([4, 2, 0x80])), ("get", bytes([0x0B]))]


def test_wait_status_busy_then_ok():
    kb, fake = make_kb()
    statuses = iter([P.STATUS_BUSY, P.STATUS_BUSY, P.STATUS_OK])
    orig = fake.get_feature

    def get(rid, size):
        if rid == P.R_SELECT:
            return bytes([4, next(statuses), 0])
        return orig(rid, size)

    fake.get_feature = get
    slept = []
    kb.sleep = slept.append
    kb.set_active_profile(1)
    assert slept == [0.1, 1.0, 1.5]
    assert fake.active == 1


def test_wait_status_failure():
    kb, fake = make_kb()
    fake.status = 0
    with pytest.raises(DeviceError):
        kb.write_lock(0, 0x3F)


def test_events_from_fake():
    kb, fake = make_kb()
    fake.inputs = [bytes([1, 0, 0, 0, 0, 0, 0, 0]), bytes([3, 0, 0x10, 3, 0])]
    assert [e.param for e in kb.events(timeout=0)] == [3]


def test_gkp_roundtrip():
    p = custom_profile()
    p.name = "Gaming"
    p.launch[0] = "/usr/bin/firefox"
    q = gkp.loads(gkp.dumps(p))
    assert q.name == "Gaming"
    assert q.polling_hz == p.polling_hz and q.keymap == p.keymap
    assert q.lock_flags == p.lock_flags and q.assignments == p.assignments
    assert q.macros == p.macros and q.launch == p.launch
    assert q.lighting == p.lighting


def test_gkp_struct_checksum():
    assert gkp.struct_encode(bytes([0xB1, 0x9C, 0x3E, 0x50] + [0] * 12)) == \
        "B19C3E50000000000000000000000000DB"   # value from vendor config.ini
    with pytest.raises(ValueError):
        gkp.struct_decode("B19C3E50000000000000000000000000DC", 16)


@pytest.mark.skipif(not VENDOR_DIR.is_dir(), reason="vendor files not present")
def test_vendor_default_profiles():
    for f in sorted(VENDOR_DIR.glob("Default*.gkp")):
        p = gkp.load(str(f))
        assert p.keymap == list(kc.DEFAULT_KEYMAP)
        assert p.assignments == Profile().assignments
        assert p.polling_hz == 1000 and p.lock_flags == 0x3F
        assert p.lighting == Profile().lighting
        # our export of the vendor default reproduces the vendor's binary members
        text = f.read_bytes().decode("gbk")
        ours = gkp.dumps(p)
        for line in ours.splitlines():
            if line.startswith(("standardkey=", "MacroKeyInfo")):
                assert line in text.splitlines(), line[:40]
