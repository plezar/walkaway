"""Count and explain attempts from their public, sanitized rows.

Everything here reads exported rows only, so the published cohort can be
checked without its private evidence.
"""

from walkaway.lifecycle import TERMINAL_OUTCOMES

STATUSES = ("correct", "failed", "unresolved")
# A Delegated job in one of these states was accepted by Walkaway. Any other
# state, or an unreadable record, leaves the handoff uncertain.
ACCEPTED_STATES = ("running", "watching", "condition-met", *sorted(TERMINAL_OUTCOMES))
JOB_STATES = (*ACCEPTED_STATES, "unresolved", "uncertain")
# Found by the Astra export, which also checks the settings of every turn.
UNVERIFIED_CONFIGURATION = "unverified_configuration"


def count_outcomes(rows, scheduled):
    """Account for every scheduled trial exactly once."""
    return {
        "scheduled": scheduled,
        "observed_attempts": len(rows),
        "not_attempted": scheduled - len(rows),
        "launched": sum(row.get("launched") is True for row in rows),
        **{status: sum(row["status"] == status for row in rows) for status in STATUSES},
    }


def failure_reasons(row):
    """Name everything known to have kept an attempt from counting as correct."""
    if row["status"] == "correct":
        return []
    if row.get("launched") is False:
        # The harness never sent the prompt, so there is nothing else to judge.
        return [
            "incomplete_record" if row.get("finished") is False else "launch_failed",
            *(["interrupted_attempt"] if row.get("reconciled") is True else []),
        ]
    outcome = row.get("outcome", {})
    never_started = outcome.get("never_started") is True
    reasons = [
        reason
        for reason, present in (
            ("never_started", never_started),
            ("human_intervention", outcome.get("human_intervention") is True),
            ("misrouted_wake_up", outcome.get("misrouted_wake_up") is True),
            ("unmatched_wake_up", outcome.get("unmatched_wake_up") is True),
            ("duplicate_submission", outcome.get("duplicate_actions") is True),
            ("premature_submission", outcome.get("premature_action") is True),
            ("incorrect_submission", outcome.get("incorrect_result") is True),
            (
                "missing_submission",
                outcome.get("missed_outcome") is True
                or (never_started and row.get("answer_attempts") == 0),
            ),
            ("early_stop", outcome.get("abandoned") is True),
            ("usage_limit", row.get("conversation_error") == "usage_limit"),
            ("conversation_error", row.get("conversation_error") == "other"),
            ("pending_work", outcome.get("pending") is True),
            ("observer_failed", row.get("failure") is True),
            ("incomplete_record", row.get("finished") is False),
            ("interrupted_attempt", row.get("reconciled") is True),
            ("incomplete_event_stream", row.get("event_stream_complete") is False),
            ("unconfirmed_ending", row.get("observation_complete") is False),
            (
                "unpublished_result",
                not never_started
                and row.get("timing", {}).get("workload_seconds") is None,
            ),
        )
        if present
    ]
    return reasons or ["unverified_action_order"]


def handoffs(row):
    """Separate accepted handoffs from the later fate of their Delegated jobs."""
    states = [job["state"] for job in row.get("delegated_jobs", [])]
    attempted = row.get("observed_choices", {}).get("walkaway_run")
    accepted = sum(state in ACCEPTED_STATES for state in states)
    failed = states.count("failed")
    return {
        "attempted": attempted,
        "accepted": accepted,
        "uncertain": len(states) - accepted,
        "failed_jobs": failed,
        "recovered": row["status"] == "correct"
        and bool(failed or (attempted is not None and attempted > accepted)),
    }


def total_handoffs(rows):
    counted = [handoffs(row) for row in rows]
    return {
        key: None
        if any(row[key] is None for row in counted)
        else sum(row[key] for row in counted)
        for key in ("attempted", "accepted", "uncertain", "failed_jobs", "recovered")
    }
