import pytest

from walkaway import delivery, hosts, lifecycle


class Conversation:
    receipt = None
    sends = 0

    def reconcile(self, wake_id, *, queued=False):
        return self.receipt

    def process(self):
        return "process-1"

    def deliver(self, wake_id, message, before_send):
        self.sends += 1
        before_send(self.process())
        assert (
            message
            == f'Walkaway Wake-up {wake_id}. Local job job "Analysis" succeeded.'
        )
        return self.receipt


@pytest.fixture
def job(tmp_path):
    job = {
        "id": "job",
        "kind": "local",
        "state": "succeeded",
        "label": "Analysis",
        "wake_up": {"id": "wake", "state": "pending"},
    }
    lifecycle.save(tmp_path, job)
    return job


def test_delivery_checkpoints_before_send_and_recovers(tmp_path, job, monkeypatch):
    class Interrupted(Conversation):
        def deliver(self, wake_id, message, before_send):
            super().deliver(wake_id, message, before_send)
            wake = lifecycle.read_job(tmp_path / "job.json")["wake_up"]
            assert wake["state"] == "uncertain"
            assert wake["sent_to"] == "process-1"
            raise KeyboardInterrupt

    conversation = Interrupted()
    monkeypatch.setattr(hosts, "conversation_of", lambda *_: conversation)
    with pytest.raises(KeyboardInterrupt):
        delivery.deliver(tmp_path, job["id"])
    conversation.receipt = "receipt"
    delivery.deliver(tmp_path, job["id"])
    delivery.deliver(tmp_path, job["id"])
    wake = lifecycle.read_job(tmp_path / "job.json")["wake_up"]
    assert wake["state"] == "delivered" and wake["turn_id"] == "receipt"
    assert conversation.sends == 1


def test_held_notification_retries_and_replacement_process_receives_wake_up(
    tmp_path, job, monkeypatch
):
    from walkaway import notification

    conversation = Conversation()
    monkeypatch.setattr(hosts, "conversation_of", lambda *_: conversation)
    monkeypatch.setattr(
        conversation, "describe", lambda: "Claude Code session", raising=False
    )
    now = 100.0
    monkeypatch.setattr(delivery.time, "time", lambda: now)
    notifications = []

    def post(text):
        notifications.append(text)
        if len(notifications) == 1:
            raise OSError("temporary failure")

    monkeypatch.setattr(notification, "post", post)
    delivery.deliver(tmp_path, job["id"])
    now = 109.0
    delivery.deliver(tmp_path, job["id"])
    assert notifications == []
    now = 110.0
    delivery.deliver(tmp_path, job["id"])
    assert lifecycle.read_job(tmp_path / "job.json")["wake_up"]["notified"] == []
    delivery.deliver(tmp_path, job["id"])
    delivery.deliver(tmp_path, job["id"])
    assert len(notifications) == 2
    assert "Approve" in notifications[-1]
    assert conversation.sends == 1
    monkeypatch.setattr(conversation, "process", lambda: "process-2")
    delivery.deliver(tmp_path, job["id"])
    assert conversation.sends == 2
    assert (
        lifecycle.read_job(tmp_path / "job.json")["wake_up"]["sent_to"] == "process-2"
    )
    conversation.receipt = "receipt"
    delivery.deliver(tmp_path, job["id"])
    assert lifecycle.read_job(tmp_path / "job.json")["wake_up"]["state"] == "delivered"


def test_rejected_and_unreachable_wake_up_remains_retryable(tmp_path, job, monkeypatch):
    from walkaway import notification

    class Unavailable(Conversation):
        def deliver(self, wake_id, message, before_send):
            self.sends += 1
            if self.sends == 1:
                before_send(self.process())
                raise lifecycle.DeliveryRejected("refused")
            if self.sends < 4:
                raise lifecycle.Unreachable("resume the conversation")
            before_send(self.process())
            return "receipt"

    conversation = Unavailable()
    notices = []
    monkeypatch.setattr(hosts, "conversation_of", lambda *_: conversation)
    monkeypatch.setattr(notification, "post", notices.append)
    delivery.deliver(tmp_path, job["id"])
    wake = lifecycle.read_job(tmp_path / "job.json")["wake_up"]
    assert wake["state"] == "pending" and wake["error"] == "refused"
    delivery.deliver(tmp_path, job["id"])
    delivery.deliver(tmp_path, job["id"])
    assert len(notices) == 1 and "resume the conversation" in notices[0]
    assert lifecycle.read_job(tmp_path / "job.json")["wake_up"]["state"] == "pending"
    delivery.deliver(tmp_path, job["id"])
    wake = lifecycle.read_job(tmp_path / "job.json")["wake_up"]
    assert wake["state"] == "delivered" and "error" not in wake


def test_concurrent_delivery_and_worker_completion_preserve_record(
    tmp_path, job, monkeypatch
):
    import fcntl
    from concurrent.futures import ThreadPoolExecutor
    from queue import Queue
    from threading import Event

    from walkaway import local

    job.update(state="running", argv=["true"], policy=[], policy_executable="/policy")
    lifecycle.save(tmp_path, job)
    checkpointed = Event()
    release = Event()
    contenders = Queue()
    flock = fcntl.flock

    def observe_contention(file, operation):
        if operation == fcntl.LOCK_EX:
            try:
                flock(file, operation | fcntl.LOCK_NB)
            except BlockingIOError:
                contenders.put(True)
            else:
                return
        flock(file, operation)

    monkeypatch.setattr(fcntl, "flock", observe_contention)

    class Blocking(Conversation):
        def deliver(self, wake_id, message, before_send):
            self.sends += 1
            before_send(self.process())
            checkpointed.set()
            assert release.wait(5)
            return "receipt"

    conversation = Blocking()
    monkeypatch.setattr(hosts, "conversation_of", lambda *_: conversation)
    with ThreadPoolExecutor(max_workers=3) as pool:
        first = pool.submit(delivery.deliver, tmp_path, job["id"])
        try:
            assert checkpointed.wait(5)
            second = pool.submit(delivery.deliver, tmp_path, job["id"])
            worker = pool.submit(local.execute, tmp_path / "job.json")
            # Both contenders must encounter the held record lock before
            # the first delivery is allowed to persist its receipt.
            assert contenders.get(timeout=5)
            assert contenders.get(timeout=5)
        finally:
            release.set()
        first.result(timeout=5)
        second.result(timeout=5)
        worker.result(timeout=5)

    latest = lifecycle.read_job(tmp_path / "job.json")
    assert conversation.sends == 1
    assert latest["wake_up"]["state"] == "delivered"
    assert latest["exit_code"] == 0 and latest["evidence"] == "local process exit"
