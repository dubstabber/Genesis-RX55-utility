import pytest

from rx55 import keycodes as kc
from rx55 import protocol as P
from rx55.model import AssignType, KeyAssignment, Lighting, Macro, MacroEvent, Profile


def vendor_encode_macro(events):
    """Literal transcription of Monitor.EXE Dev_WriteMacro_R9 (0x404D60)
    record encoding, *including* its quirks. events = [(code, flag, delay_after_ms)]
    with flag 1 = down, 2 = up, delay stored on the previous event."""
    out = []
    ext = 0
    for i, (code, flag, _after) in enumerate(events):
        if i:
            n = events[i - 1][2] // 50
            if events[i][2] % 50 >= 25:  # vendor bug: looks at this event's delay
                n += 1
            if n > 0x7F:
                if n >= 0x17E:
                    if n >= 0x27D:
                        n3, v12 = 3, (n - 127) // 4
                        n = n - 4 * v12
                    else:
                        n3, v12 = 2, (n - 127) // 2
                        n = n - 2 * v12
                else:
                    v12, n3, n = n - 127, 1, 127
                if ext < 10:
                    out.append((n3, v12 & 0xFF))
                    ext += 1
        else:
            n = 0
        if flag != 1:
            n |= 0x80
        out.append((code, n & 0xFF))
    return out


def test_select_and_simple_reports():
    assert P.select(2, P.SEL_KEYMAP) == bytes([4, 2, 0x40])
    assert P.set_active_profile(3) == bytes([5, 3, 3])
    assert P.write_lock(1, 0x33) == bytes([7, 4, 1, 0x33])
    assert P.write_polling(4, 125) == bytes([0x0B, 8, 4, 8, 0, 0, 0, 0])
    assert P.write_polling(0, 1000)[3] == 1
    assert P.session_command() == bytes([0x10, 3, 0])
    code = bytes(range(16))
    assert P.write_access_code(code) == bytes([0x11, 0x12]) + code


def test_report_sizes_match_descriptor():
    for rid, size in P.REPORT_SIZE.items():
        assert size >= 3
    assert len(P.write_keymap(0, list(kc.DEFAULT_KEYMAP))) == 152
    assert len(P.write_assignments(0, Profile().assignments)) == 48
    assert len(P.write_macro(0, 5, Macro())) == 130
    assert len(P.write_lighting(0, Lighting())) == 13


def test_keymap_default_is_factory_matrix():
    data = P.write_keymap(0, list(kc.DEFAULT_KEYMAP))
    assert data[:8] == bytes([6, 0x98, 0, 0, 0, 0, 0, 0])
    assert data[8:] == bytes(kc.MATRIX_DEFAULT)
    assert P.parse_keymap(data) == list(kc.DEFAULT_KEYMAP)


def test_keymap_remap_and_unmappable_keys():
    km = list(kc.DEFAULT_KEYMAP)
    caps = kc.UI_KEYS.index(0x39)
    esc = kc.UI_KEYS.index(0x29)
    km[caps] = 0xE0          # CapsLock -> LeftCtrl
    km[esc] = 0x04           # Esc cannot be remapped by this firmware/table
    data = P.write_keymap(1, km)
    parsed = P.parse_keymap(data)
    assert parsed[caps] == 0xE0
    assert parsed[esc] == 0x29
    assert data[8 + kc.MATRIX_DEFAULT.index(0x39)] == 0xE0


def test_assignment_wire_format():
    cases = [
        (KeyAssignment(AssignType.SHORTCUT, 1, 0x1F), bytes([2, 1, 0x1F])),
        (KeyAssignment(AssignType.COMBO, 4, 0x2B), bytes([9, 4, 0x2B])),
        (KeyAssignment(AssignType.MEDIA, 0, 0xBA), bytes([6, 0xBA, 0])),
        (KeyAssignment(AssignType.KEY, 0, 0x04), bytes([10, 0, 4])),
        (KeyAssignment(AssignType.MOUSE, 3, 0), bytes([7, 3, 0])),
        (KeyAssignment(AssignType.FIRMWARE, 7, 0), bytes([4, 7, 0])),
        (KeyAssignment(AssignType.LAUNCH, 6, 0), bytes([11, 6, 0])),
        (KeyAssignment(AssignType.MACRO, 0, 0), bytes([3, 0, 0])),
        (KeyAssignment(AssignType.FIRE_KEY, 0, 0), bytes([5, 0, 0])),
    ]
    for a, wire in cases:
        assert a.to_wire() == wire
        assert KeyAssignment.from_wire(wire) == a


def test_default_assignments_report():
    data = P.write_assignments(2, Profile().assignments)
    assert data[:3] == bytes([8, 0x30, 2])
    assert data[3:6] == bytes([2, 1, 0x23])        # M6 = Ctrl+6
    assert data[3 + 3 * 5:6 + 3 * 5] == bytes([2, 1, 0x1E])  # M1 = Ctrl+1
    assert data[3 + 3 * 14:] == bytes([11, 14, 0])
    assert P.parse_assignments(data) == Profile().assignments


@pytest.mark.parametrize("delays", [
    [0, 50, 100, 6350],
    [0, 1000, 20, 0, 3000],
    [0, 6400, 50, 19000, 31750, 40150],  # vendor-exact (even n-127 for 2x/4x)
])
def test_macro_records_match_vendor(delays):
    evs = [MacroEvent(0x04 + i, i % 2 == 0, d) for i, d in enumerate(delays)]
    vendor_in = [(e.code, 1 if e.down else 2,
                  evs[i + 1].delay_ms if i + 1 < len(evs) else 0) for i, e in enumerate(evs)]
    assert P.encode_macro_records(evs) == vendor_encode_macro(vendor_in)


def test_macro_long_delays_roundtrip():
    # 382 units: vendor would produce a remainder of 128 (overflowing the
    # release bit); ours must stay correct.
    delays = [0, 382 * 50, 637 * 50, 1147 * 50, 128 * 50]
    evs = [MacroEvent(0x10 + i, bool(i % 2), d) for i, d in enumerate(delays)]
    recs = P.encode_macro_records(evs)
    assert all((d & 0x7F) <= 127 for _, d in recs)
    assert P.decode_macro_records(recs) == evs


def test_macro_report_roundtrip():
    m = Macro("hello", 3, [MacroEvent(0xE1, True), MacroEvent(0x0B, True, 100),
                           MacroEvent(0x0B, False, 50), MacroEvent(0xE1, False, 9000),
                           MacroEvent(0xF1, True, 0), MacroEvent(0xF1, False, 150)])
    data = P.write_macro(1, 7, m)
    assert data[:5] == bytes([9, 0x82, 1, 7, 3])
    assert data[5:10] == b"hello"
    assert data[29] == 7    # 6 events + 1 extension record (9000 ms = 180 units)
    assert P.parse_macro(data) == m


def test_macro_limits():
    with pytest.raises(ValueError):
        P.encode_macro_records([MacroEvent(4, True)] * 41)
    with pytest.raises(ValueError):
        P.encode_macro_records([MacroEvent(4, True, 0)] + [MacroEvent(5, True, 10000)] * 11)


def test_lighting_report():
    lt = Lighting(switch=1, effect=0, color=2, color_flag=0, control=4, timeout=15)
    data = P.write_lighting(3, lt)
    assert data == bytes([0x0A, 0x0C, 3, 1, 1, 0, 0, 0, 4, 15, 1, 1, 0x7F])
    lt.color_flag = 1
    assert P.write_lighting(3, lt)[6:8] == bytes([3, 1])
    parsed = P.parse_lighting(P.write_lighting(3, lt))
    assert (parsed.switch, parsed.color, parsed.control, parsed.timeout) == (1, 2, 4, 15)


def test_events():
    ev = P.parse_event(bytes([3, 0, 0x10, 2, 0]))
    assert ev == P.Event(P.EV_PROFILE, 2)
    assert "profile" in ev.describe()
    ev = P.parse_event(bytes([3, 0, 0x60, 0x23, 0]))
    assert ev.code == P.EV_MEDIA and "play-pause" in ev.describe()
    assert P.parse_event(bytes([1, 0, 0, 0, 0])) is None


def test_combo_parsing():
    assert kc.parse_combo("ctrl+shift+a") == (3, 0x04)
    assert kc.parse_combo("Win+L") == (8, 0x0F)
    assert kc.format_combo(5, 0x2B) == "Ctrl+Alt+Tab"
    assert kc.parse_slot("M1") == 5 and kc.parse_slot("m7") == 1 and kc.parse_slot("P") == 2
    with pytest.raises(ValueError):
        kc.parse_combo("hyper+a")
