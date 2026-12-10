from datetime import UTC, datetime, timedelta

from vigil.chart import BUCKETS, latency_chart, ms, nice_step

END = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
START = END - timedelta(days=1)
BUCKET = timedelta(days=1) / BUCKETS


def test_nice_step():
    assert nice_step(100) == 20
    assert nice_step(1100) == 250
    assert nice_step(3.3) == 1
    assert nice_step(0.9) == 0.2


def test_ms_labels():
    assert ms(250) == "250 ms" and ms(1500) == "1.5 s" and ms(2.5) == "2.5 ms"


def test_chart_scales_latency_and_splits_lines_at_gaps():
    checks = [
        (START + BUCKET * 0, True, 100.0),
        (START + BUCKET * 0.5, True, 300.0),  # same bucket: averaged to 200
        (START + BUCKET * 1, True, 400.0),
        (START + BUCKET * 2, False, None),  # failure, no latency: a gap and a failure mark
        (START + BUCKET * 3, True, 100.0),
    ]
    chart = latency_chart(checks, [], START, END, p50=150, p95=400)
    # Peak is 400 * 1.1 = 440, step 100, so the axis runs to 500.
    assert [label for _, label in chart.y_ticks] == [
        "0 ms",
        "100 ms",
        "200 ms",
        "300 ms",
        "400 ms",
        "500 ms",
    ]
    assert chart.y_ticks[0][0] == 100 and chart.y_ticks[-1][0] == 0
    assert len(chart.lines) == 2
    first = [tuple(map(float, p.split(","))) for p in chart.lines[0].split()]
    assert [y for _, y in first] == [60.0, 20.0]
    assert chart.failures == [round(2 * 100 / BUCKETS, 3)]
    assert (chart.p50, chart.p95) == (70.0, 20.0)


def test_chart_ticks_every_four_hours_and_clips_incidents():
    checks = [(START + timedelta(hours=1), True, 50.0)]
    incidents = [
        (START - timedelta(hours=2), START + timedelta(hours=6)),
        (END - timedelta(hours=3), None),
    ]
    chart = latency_chart(checks, incidents, START, END, None, None)
    assert [label for _, label in chart.x_ticks] == ["16:00", "20:00", "00:00", "04:00", "08:00"]
    assert chart.incidents == [(0.0, 25.0), (87.5, 12.5)]
    assert chart.p50 is None


def test_chart_without_data_is_empty():
    chart = latency_chart([(START, False, None)], [], START, END, None, None)
    assert chart.lines == [] and chart.y_ticks == []
