"""Pure outreach rules: what status a follow-up or referral moves to after a call. No DB access.

Proposal: "Worse" or no answer after N tries goes to an escalation list (N = followup.max_attempts).
Escalations are worded "please verify", never "care was missed".
"""

from dataclasses import dataclass

from outreach.models import FollowUpStatus, Outcome, ReferralStatus

# Outcomes a staff member may record for a camp referral call (no clinical outcome there).
REFERRAL_OUTCOMES = (Outcome.NO_ANSWER,)


@dataclass(frozen=True)
class StatusChange:
    status: str
    reason: str  # shown on screen and stored in the audit log


def follow_up_after_call(outcome: str, no_answer_count: int, max_attempts: int) -> StatusChange:
    """Status of a FollowUp after a call. `no_answer_count` includes the call just logged."""
    if outcome == Outcome.WORSE:
        return StatusChange(FollowUpStatus.ESCALATED, "Patient reports feeling worse")
    if outcome == Outcome.NO_ANSWER:
        if no_answer_count >= max_attempts:
            return StatusChange(FollowUpStatus.ESCALATED, f"No answer after {no_answer_count} tries")
        return StatusChange(FollowUpStatus.DUE, f"No answer ({no_answer_count} of {max_attempts} tries)")
    if outcome == Outcome.RETURNED:
        return StatusChange(FollowUpStatus.DONE, "Patient has returned to hospital")
    return StatusChange(FollowUpStatus.DONE, f"Call completed: {Outcome(outcome).label.lower()}")


def referral_after_no_answer(no_answer_count: int, max_attempts: int) -> StatusChange:
    """Status of a CampReferral after an unanswered call. Reached = staff mark it booked themselves."""
    if no_answer_count >= max_attempts:
        return StatusChange(ReferralStatus.UNREACHABLE, f"No answer after {no_answer_count} tries")
    return StatusChange(ReferralStatus.WAITING, f"No answer ({no_answer_count} of {max_attempts} tries)")


def split_name(full_name: str) -> tuple[str, str, str]:
    """'Mary Wanjiru Kamau' -> ('Mary', 'Wanjiru', 'Kamau'). The resolver handles word order itself."""
    parts = full_name.split()
    if not parts:
        return "", "", ""
    if len(parts) == 1:
        return parts[0], "", ""
    return parts[0], " ".join(parts[1:-1]), parts[-1]
