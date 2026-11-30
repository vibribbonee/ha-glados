"""A chime around each speaker's turn, as the facility does it."""

from custom_components.glados.announce import chime_plan


def _plan(*who, opened=()):
    return [(o, c) for o, _, c in chime_plan([(w, {}) for w in who], opened)]


def test_each_speaker_in_and_out() -> None:
    assert _plan("glados") == [(True, True)]
    # The Announcer, then GLaDOS on it: two turns, two pairs.
    assert _plan("announcer", "glados") == [(True, True), (True, True)]


def test_the_announcer_cutting_in_nests() -> None:
    assert _plan("glados", "announcer", "glados") == [(True, False), (True, True), (False, True)]


def test_already_opened() -> None:
    # The birthday song had the chime-in; her line after it only closes.
    assert _plan("glados", opened=("glados",)) == [(False, True)]
