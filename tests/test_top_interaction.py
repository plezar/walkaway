from walkaway.top_interaction import DashboardInteraction

SECOND = 10**9
NOW = 100 * 3600 * SECOND


def job(identifier, age=0, state="running", **fields):
    return {
        "id": identifier,
        "submitted_at_ns": NOW - age * SECOND,
        "state": state,
        **fields,
    }


def refresh(interaction, now, jobs):
    interaction.refresh(now, lambda: (NOW, jobs))


def frame(interaction, now):
    result = interaction.frame(now)
    assert result is not None
    return result


def test_navigation_retains_identity_and_clamps_after_refresh():
    interaction = DashboardInteraction()
    first, second, third = job("first"), job("second", 1), job("third", 2)
    refresh(interaction, 0, [third, second, first])
    interaction.input(b"kkj")
    assert frame(interaction, 0).selected_job == second
    refresh(interaction, 1, [job("second"), job("first", 1), third])
    assert frame(interaction, 1).selected_job == job("second")
    interaction.input(b"jjjj")
    assert frame(interaction, 1.125).selected_job == third
    refresh(interaction, 2, [first, second])
    assert frame(interaction, 2).selected_job == second
    refresh(interaction, 3, [])
    assert frame(interaction, 3).selected_job is None
    interaction.input(b"jj")
    refresh(interaction, 4, [first, second])
    assert frame(interaction, 4).selected_job == first


def test_filter_refresh_and_viewport_follow_selected_job():
    interaction = DashboardInteraction()
    old = job("old", 25 * 3600, "succeeded", wake_up={"state": "delivered"})
    recent = job(
        "recent",
        26 * 3600,
        "succeeded",
        finished_at_ns=NOW,
        wake_up={"state": "delivered"},
    )
    outstanding = job("outstanding", 48 * 3600)
    jobs = [old, recent, outstanding]
    refresh(interaction, 0, jobs)
    assert frame(interaction, 0).jobs == [outstanding, recent]
    interaction.input(b"a")
    refresh(interaction, 0.125, jobs)
    interaction.input(b"jj")
    current = frame(interaction, 0.125)
    assert current.show_all
    assert current.jobs == [outstanding, old, recent]
    assert current.selected_job == recent
    assert list(current.viewport(10, 5)) == [2]
    interaction.input(b"k")
    assert frame(interaction, 0.25).selected_job == old
    interaction.input(b"a")
    refresh(interaction, 0.375, jobs)
    current = frame(interaction, 0.375)
    assert not current.show_all
    assert current.selected_job == recent
    assert list(current.viewport(10, 5)) == [1]


def test_fragmented_input_timeout_and_quit():
    interaction = DashboardInteraction()
    jobs = [job("first"), job("second", 1), job("third", 2)]
    refresh(interaction, 0, jobs)
    assert not interaction.input(b"\x1b")
    assert not interaction.input(b"[")
    assert not interaction.input(b"1;5Bj")
    assert frame(interaction, 0).selected_job == jobs[2]
    assert not interaction.input(b"\x1bO")
    assert not interaction.input(b"A")
    assert frame(interaction, 0.125).selected_job == jobs[1]
    assert not interaction.input(b"\x1b[")
    interaction.input_timeout()
    assert not interaction.input(b"A\x1bq\x1b[C?")
    assert frame(interaction, 0.25).selected_job == jobs[1]
    assert interaction.input(b"qj")
    assert frame(interaction, 0.375).selected_job == jobs[1]
    assert interaction.input(b"\x03")
    assert interaction.input(b"")


def test_refresh_and_animation_deadlines_are_independent():
    interaction = DashboardInteraction()
    refresh(interaction, 0, [job("first")])
    assert frame(interaction, 0).spinner == "◜"
    assert interaction.timeout(0.0625) == 0.0625
    assert interaction.frame(0.0625) is None
    refresh(interaction, 0.125, [job("second")])
    current = frame(interaction, 0.125)
    assert current.spinner == "◠"
    assert current.selected_job == job("first")
    assert [frame(interaction, n / 8).spinner for n in range(2, 7)] == list("◝◞◡◟◜")
    refresh(interaction, 1, [job("second")])
    assert frame(interaction, 1).selected_job == job("second")
    interaction.input(b"a")
    refresh(interaction, 1.01, [job("third")])
    assert interaction.frame(1.01) is None
    current = frame(interaction, 1.125)
    assert current.show_all
    assert current.selected_job == job("third")
