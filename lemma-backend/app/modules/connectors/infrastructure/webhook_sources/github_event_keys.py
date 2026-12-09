"""The idempotency key of a GitHub delivery: one function per event.

`X-GitHub-Delivery` is per delivery, so a redelivery would fire every matched
schedule twice. The key is derived from the event's own content instead, by
the function its event names (``source_event_id``).
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping

from app.modules.schedule.contracts import WebhookPayload


def _mapping(value: object) -> Mapping[str, object]:
    """Treat malformed nested webhook objects as absent, not as exceptions."""
    return value if isinstance(value, dict) else {}


def _required_text(value: object) -> str | None:
    """Return a nonblank string identity component without coercing other types."""
    return value if isinstance(value, str) and value.strip() else None


def _required_id(value: object) -> str | None:
    """Accept GitHub's integer IDs (or nonblank string forms), never bool/None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value) if value > 0 else None
    return _required_text(value)


def _push_key(payload: WebhookPayload) -> str | None:
    # A push is a ref transition, not just a commit. Two branches can point at
    # the same `after` SHA, and the same ref can reach that SHA from different
    # prior tips. Include all three required GitHub fields so distinct pushes
    # remain distinct while a redelivery of one transition stays idempotent.
    ref = _required_text(payload.get("ref"))
    before = _required_text(payload.get("before"))
    after = _required_text(payload.get("after"))
    if not all((ref, before, after)):
        return None
    return f"{ref}:{before}:{after}"


def _pull_request_key(payload: WebhookPayload) -> str | None:
    pull_request = _mapping(payload.get("pull_request"))
    head = _mapping(pull_request.get("head"))
    pull_request_id = _required_id(pull_request.get("id"))
    action = _required_text(payload.get("action"))
    head_sha = _required_text(head.get("sha"))
    if not all((pull_request_id, action, head_sha)):
        return None
    return f"{pull_request_id}:{action}:{head_sha}"


def _review_key(payload: WebhookPayload) -> str | None:
    # A review is submitted once and dismissed once, but its body can be edited
    # any number of times, and the body is the only thing an edit changes -- a
    # review carries no `updated_at`. Without it the second edit would collapse
    # onto the first and never fire.
    review = _mapping(payload.get("review"))
    review_id = _required_id(review.get("id"))
    action = _required_text(payload.get("action"))
    state = _required_text(review.get("state"))
    body = review.get("body")
    if not all((review_id, action, state)) or (
        body is not None and not isinstance(body, str)
    ):
        return None
    return f"{review_id}:{action}:{state}:{body}"


def _review_comment_key(payload: WebhookPayload) -> str | None:
    # `updated_at` moves on every edit, so each edit is its own event, while a
    # redelivery -- the same payload, byte for byte -- names the same instant.
    comment = _mapping(payload.get("comment"))
    comment_id = _required_id(comment.get("id"))
    action = _required_text(payload.get("action"))
    updated_at = _required_text(comment.get("updated_at"))
    if not all((comment_id, action, updated_at)):
        return None
    return f"{comment_id}:{action}:{updated_at}"


def _issue_key(payload: WebhookPayload) -> str | None:
    issue = _mapping(payload.get("issue"))
    issue_id = _required_id(issue.get("id"))
    action = _required_text(payload.get("action"))
    if not issue_id or not action:
        return None
    return f"{issue_id}:{action}"


def _issue_comment_key(payload: WebhookPayload) -> str | None:
    comment = _mapping(payload.get("comment"))
    comment_id = _required_id(comment.get("id"))
    action = _required_text(payload.get("action"))
    if not comment_id or not action:
        return None
    return f"{comment_id}:{action}"


def _workflow_run_key(payload: WebhookPayload) -> str | None:
    # "Re-run jobs" keeps the run's id and walks it through requested,
    # in_progress and completed again; `run_attempt` is what tells the second
    # completion from a redelivery of the first.
    run = _mapping(payload.get("workflow_run"))
    run_id = _required_id(run.get("id"))
    action = _required_text(payload.get("action"))
    status = _required_text(run.get("status"))
    if not all((run_id, action, status)):
        return None
    return f"{run_id}:{run.get('run_attempt')}:{action}:{status}"


def _check_suite_key(payload: WebhookPayload) -> str | None:
    suite = _mapping(payload.get("check_suite"))
    suite_id = _required_id(suite.get("id"))
    action = _required_text(payload.get("action"))
    status = _required_text(suite.get("status"))
    updated_at = _required_text(suite.get("updated_at"))
    if not all((suite_id, action, status, updated_at)):
        return None
    # A GitHub App can receive requested/rerequested check_suite actions. A
    # rerequest resets status to queued on the same suite id; updated_at moves
    # for each new request, while a redelivery carries the same timestamp.
    return f"{suite_id}:{action}:{status}:{suite.get('conclusion')}:{updated_at}"


def _check_run_key(payload: WebhookPayload) -> str | None:
    # Unlike a suite, a run's status is not enough on its own: `rerequested`
    # and `requested_action` arrive for a run that has already completed, with
    # the same status and conclusion as the `completed` delivery before them,
    # and two different buttons on one run differ only by their identifier.
    # An App may also re-run a check in place, and it can finish with the
    # conclusion it had before; `completed_at` is what tells that second
    # completion from a redelivery of the first.
    run = _mapping(payload.get("check_run"))
    run_id = _required_id(run.get("id"))
    action = _required_text(payload.get("action"))
    status = _required_text(run.get("status"))
    if not all((run_id, action, status)):
        return None
    button = _mapping(payload.get("requested_action")).get("identifier")
    return (
        f"{run_id}:{action}:{status}"
        f":{run.get('conclusion')}:{run.get('completed_at')}:{button}"
    )


def _release_key(payload: WebhookPayload) -> str | None:
    release = _mapping(payload.get("release"))
    release_id = _required_id(release.get("id"))
    action = _required_text(payload.get("action"))
    if not release_id or not action:
        return None
    return f"{release_id}:{action}"


def _dependabot_alert_key(payload: WebhookPayload) -> str | None:
    # An alert has no global id, only a number within its repository -- which
    # `source_event_id` already folds in. One alert walks through created,
    # dismissed, reopened, fixed and reintroduced, possibly more than once;
    # `updated_at` moves on each transition, so a second dismissal is a new
    # event while a redelivery of the first names the same instant.
    alert = _mapping(payload.get("alert"))
    number = _required_id(alert.get("number"))
    action = _required_text(payload.get("action"))
    updated_at = _required_text(alert.get("updated_at"))
    if not all((number, action, updated_at)):
        return None
    return f"{number}:{action}:{updated_at}"


def _deployment_status_key(payload: WebhookPayload) -> str | None:
    # Every state a deployment moves through is a new status with its own id,
    # created once: the id alone tells a redelivery from the next state.
    status = _mapping(payload.get("deployment_status"))
    status_id = _required_id(status.get("id"))
    action = _required_text(payload.get("action"))
    if not status_id or not action:
        return None
    return f"{status_id}:{action}"


# Dict dispatch rather than a chain of `if event == ...`: one function per event
# stays under the complexity gate, and an event with no entry is a lookup miss
# rather than a fall-through into the wrong branch.
_EVENT_KEYS: dict[str, Callable[[WebhookPayload], str | None]] = {
    "push": _push_key,
    "pull_request": _pull_request_key,
    "pull_request_review": _review_key,
    "pull_request_review_comment": _review_comment_key,
    "issues": _issue_key,
    "issue_comment": _issue_comment_key,
    "workflow_run": _workflow_run_key,
    "check_suite": _check_suite_key,
    "check_run": _check_run_key,
    "release": _release_key,
    "dependabot_alert": _dependabot_alert_key,
    "deployment_status": _deployment_status_key,
}


def source_event_id(
    event: str,
    installation_id: str | None,
    repository_id: object,
    payload: WebhookPayload,
) -> str | None:
    """A stable id for the *event*, not for the delivery.

    `X-GitHub-Delivery` is per-delivery: redelivering the same push -- from the
    App's advanced tab, or by GitHub's own retry -- issues a new one, and using
    it would run every matched schedule a second time for something that
    happened once.

    Derived from content instead, so a redelivery collapses onto the first
    attempt and any future transport (polling the events API, say) produces the
    same id for the same event.
    """
    key = _EVENT_KEYS.get(event)
    if key is None:
        return None
    normalized_installation = _required_id(installation_id)
    normalized_repository = _required_id(repository_id)
    if not normalized_installation or not normalized_repository:
        return None
    event_key = key(payload)
    if not event_key:
        return None
    material = (
        f"github:{event}:{normalized_installation}:{normalized_repository}:{event_key}"
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


__all__ = ["source_event_id"]
