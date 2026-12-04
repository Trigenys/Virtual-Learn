"""Pure ST-08 admission candidate: no queue, sleep, checkpoint or writer.

Trusted owner serializes calls; credits are estimated service microseconds,
not reservations. Publish returned state even on deferral. Charge before
submitting to the existing writer; rejected submission does not refund.
"""
from dataclasses import dataclass
from enum import Enum

MAX = (1 << 63) - 1


def count(n):
    if type(n) is not int or not 0 <= n <= MAX:
        raise ValueError('invalid integer budget')
    return n


class Verdict(str, Enum):
    ADMIT = 'admit'
    DEFER = 'defer'
    TOO_LARGE = 'too_large'


@dataclass(frozen=True)
class Policy:
    capacity: int
    refill_per_second: int
    cooldown_us: int
    max_gap_us: int
    max_jobs: int
    max_bytes: int
    reserve_jobs: int
    reserve_bytes: int

    def __post_init__(self):
        if not all(count(v) for v in vars(self).values()):
            raise ValueError('positive policy required')
        if self.reserve_jobs >= self.max_jobs or self.reserve_bytes >= self.max_bytes:
            raise ValueError('invalid foreground reserve')


@dataclass(frozen=True)
class State:
    generation: str
    last_us: int
    clear_since_us: int | None = None
    credits: int = 0
    remainder: int = 0


@dataclass(frozen=True)
class Offer:
    estimated_us: int
    retained_bytes: int

    def __post_init__(self):
        if not count(self.estimated_us) or not count(self.retained_bytes):
            raise ValueError('positive offer required')


def decide(policy, state, *, generation, now_us, ready, queued_jobs, queued_bytes, offer=None):
    """Owner-supplied current READY (capacity and WAL policy), not cached permission.

    Return (new state, verdict, reason). offer=None observes only. Count queued
    and running retained jobs/bytes; reserved headroom is for foreground work.
    No age override. Reset after owner change or any non-READY observation.
    """
    if type(policy) is not Policy or type(generation) is not str or not generation or type(ready) is not bool:
        raise ValueError('invalid admission context')
    for v in (now_us, queued_jobs, queued_bytes): count(v)
    if offer is not None and type(offer) is not Offer:
        raise ValueError('invalid offer')
    if state is not None and type(state) is not State:
        raise ValueError('invalid state')
    if state is None or state.generation != generation:
        state = State(generation, now_us)
    count(state.last_us); count(state.credits); count(state.remainder)
    if state.clear_since_us is not None: count(state.clear_since_us)
    if (now_us < state.last_us or state.credits > policy.capacity or state.remainder >= 1000000
            or (state.clear_since_us is not None and state.clear_since_us > state.last_us)):
        raise ValueError('invalid state or clock regression')
    if now_us - state.last_us > policy.max_gap_us:
        state = State(generation, now_us)
    if not ready:
        return State(generation, now_us), Verdict.DEFER, 'pressure'
    since = now_us if state.clear_since_us is None else state.clear_since_us
    elapsed = max(0, now_us - max(state.last_us, since + policy.cooldown_us))
    earned, rem = divmod(elapsed * policy.refill_per_second + state.remainder, 1000000)
    credits = min(policy.capacity, state.credits + earned)
    if credits == policy.capacity: rem = 0
    state = State(generation, now_us, since, credits, rem)
    if offer is None:
        return state, Verdict.DEFER, 'observation only'
    if offer.estimated_us > policy.capacity or offer.retained_bytes > policy.max_bytes-policy.reserve_bytes:
        return state, Verdict.TOO_LARGE, 'offer exceeds policy'
    if now_us - since < policy.cooldown_us:
        return state, Verdict.DEFER, 'cooldown'
    if queued_jobs + 1 > policy.max_jobs-policy.reserve_jobs or queued_bytes + offer.retained_bytes > policy.max_bytes-policy.reserve_bytes:
        return state, Verdict.DEFER, 'queue headroom'
    if credits < offer.estimated_us:
        return state, Verdict.DEFER, 'service credits'
    return State(generation, now_us, since, credits-offer.estimated_us, rem), Verdict.ADMIT, 'eligible'
