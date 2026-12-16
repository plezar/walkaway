import pytest

from walkaway import lifecycle


@pytest.mark.parametrize(
    ("task_outcome", "aggregate"),
    [("succeeded", "cancelled"), ("failed", "failed")],
)
def test_confirmed_cancellation_in_array(task_outcome, aggregate):
    job = {
        "tasks": {
            "1": {"state": "cancelled"},
            "2": {"state": "awaiting evidence"},
        },
        "policy": ["failed"],
        "wake_up": None,
    }
    lifecycle.reconcile_array(job)
    assert job["state"] == "awaiting evidence"
    assert job["wake_up"] is None

    job["tasks"]["2"]["state"] = task_outcome
    lifecycle.reconcile_array(job)
    assert job["state"] == aggregate
    assert (job["wake_up"] is not None) == (aggregate == "failed")
