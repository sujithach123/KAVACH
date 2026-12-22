from typing import Literal
from datetime import date, time
from pydantic import Field
from .schemas import Strict
from .languages import Language


class Programme(Strict):
    name: str = Field(min_length=2, max_length=120)
    season: str = Field(min_length=2, max_length=80)
    geography: str = Field(min_length=2, max_length=150)


class Site(Strict):
    name: str = Field(min_length=2, max_length=100)
    location: str = Field(min_length=2, max_length=180)


class Membership(Strict):
    user_id: str = Field(min_length=36, max_length=36)
    role: Literal["supervisor", "reviewer", "intake", "inventory", "pickup", "reporter"]
    site_id: str | None = None


class Slot(Strict):
    site_id: str
    day: date
    start_time: time
    end_time: time
    capacity: int = Field(ge=1, le=1000000)


class OfferTerms(Strict):
    family_id: str | None = None
    crop: str = Field(min_length=1, max_length=80)
    variety: str = Field(min_length=1, max_length=100)
    pack_kg: int = Field(ge=1, le=1000)
    price_paise: int = Field(ge=0, le=100000000)
    eligibility: str = Field(min_length=2, max_length=600)
    proof: str = Field(min_length=2, max_length=600)
    channels: str = Field(min_length=2, max_length=300)
    shortage_terms: str = Field(min_length=2, max_length=600)
    booking_cutoff: date
    delivery_cutoff: date
    site_ids: list[str] = Field(min_length=1, max_length=30)


class Booking(Strict):
    site_id: str
    area: str = Field(min_length=1, max_length=100)
    packs: int = Field(ge=1, le=100000)
    barrier: Literal[
        "Booking route",
        "Affordability",
        "Eligibility clarification",
        "Pickup timing",
        "Other",
        "None",
    ]
    language: Language | Literal["other"] = "en"
    contact_preference: Literal["in_person", "account_updates", "no_contact"] = (
        "in_person"
    )
    participant_ref: str | None = Field(default=None, min_length=3, max_length=80)
    existing_commitment: bool = False


class Eligibility(Strict):
    status: Literal["pending", "eligible", "ineligible"]
    reason_code: Literal[
        "approved_policy",
        "insufficient_evidence",
        "outside_policy",
        "clarification_required",
        "existing_verified_commitment",
    ]


class Funding(Strict):
    sponsor_ref: str = Field(min_length=2, max_length=120)
    ceiling_packs: int = Field(ge=1, le=10000000)
    ceiling_paise: int = Field(ge=1, le=100000000000)


class Commitment(Strict):
    supplier_ref: str = Field(min_length=2, max_length=120)
    route: Literal["ordinary", "sponsored"]
    funding_id: str | None = None
    qty: int = Field(ge=1, le=10000000)
    unit_cost_paise: int = Field(ge=0, le=100000000)
    promised_date: date


class Delay(Strict):
    promised_date: date
    reason: str = Field(min_length=2, max_length=200)


class Receipt(Strict):
    site_id: str
    lot_ref: str = Field(min_length=2, max_length=100)
    qty: int = Field(ge=1, le=10000000)
    received_date: date
    verified: bool
    event_key: str = Field(min_length=16, max_length=80)


class Reason(Strict):
    reason: str = Field(min_length=2, max_length=200)


class Move(Reason):
    site_id: str
    qty: int = Field(ge=1, le=10000000)
    event_key: str = Field(min_length=16, max_length=80)


class Damage(Reason):
    qty: int = Field(ge=1, le=10000000)
    event_key: str = Field(min_length=16, max_length=80)


class Approval(Reason):
    route: Literal["ordinary", "combined"]


class Allocation(Strict):
    lot_id: str
    slot_id: str
    qty: int = Field(ge=1, le=100000)
    consent: bool
    event_key: str = Field(min_length=16, max_length=80)
    decision_id: str | None = None


class Release(Damage):
    pass


class Handover(Strict):
    reservation_id: str
    qty: int = Field(ge=1, le=100000)
    occurred_day: date
    physically_handed_over: bool
    late_reason: str | None = Field(default=None, min_length=2, max_length=200)
    event_key: str = Field(min_length=16, max_length=80)


class OfflineBatch(Strict):
    events: list[Handover] = Field(min_length=1, max_length=100)


class Return(Damage):
    reusable: bool


class Count(Strict):
    counted: int = Field(ge=0, le=10000000)
    note: str = Field(min_length=2, max_length=250)


class Expense(Strict):
    commitment_id: str | None = None
    funding_id: str | None = None
    category: Literal["seed_purchase", "transport", "pickup", "other"]
    amount_paise: int = Field(ge=1, le=100000000000)
    reference: str = Field(min_length=2, max_length=120)
    event_key: str = Field(min_length=16, max_length=80)


class Outreach(Strict):
    area: str = Field(min_length=1, max_length=100)
    barrier: Literal["Notice", "Eligibility", "Affordability", "Pickup", "Supply"]
    evidence: Literal["confirmed", "possible", "unknown"]
    action: str = Field(min_length=2, max_length=300)
