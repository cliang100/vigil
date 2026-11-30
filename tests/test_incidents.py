from vigil.incidents import Tracker


def run(tracker, results):
    return [tracker.record(ok) for ok in results]


def test_opens_only_after_enough_failures_in_a_row():
    t = Tracker(fail_after=3, recover_after=2)
    assert run(t, [False, False, True, False, False]) == [None] * 5
    assert t.record(False) == "opened"
    assert t.down


def test_resolves_after_enough_passes_and_stays_quiet_while_down():
    t = Tracker(fail_after=1, recover_after=2, down=False)
    assert run(t, [False, False, True, False, True, True]) == [
        "opened",
        None,
        None,
        None,
        None,
        "resolved",
    ]
    assert not t.down


def test_starts_down_when_an_incident_was_already_open():
    t = Tracker(fail_after=3, recover_after=1, down=True)
    assert t.record(True) == "resolved"
