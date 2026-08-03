"""Domain models shared by the mock core-banking store, the API, and the agent.

These are the contract the admin app renders and the guardrail gate reasons over,
so they stay deliberately small and explicit.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class AccountType(StrEnum):
    EVERYDAY = "everyday"
    SAVINGS = "savings"
    CREDIT = "credit"


class CardStatus(StrEnum):
    ACTIVE = "active"
    BLOCKED = "blocked"
    EXPIRED = "expired"


class Customer(BaseModel):
    id: str
    name: str
    dob: str
    phone: str
    # Never rendered in full by the admin UI; the gate compares against it.
    verified_pin: str


class Account(BaseModel):
    id: str
    customer_id: str
    type: AccountType
    balance_aud: float
    status: str = "active"


class Card(BaseModel):
    id: str
    account_id: str
    last4: str
    status: CardStatus
    type: str = "debit"


class Transaction(BaseModel):
    id: str
    account_id: str
    date: str
    merchant: str
    amount_aud: float
    disputed: bool = False


class ActionTier(StrEnum):
    """Risk tier of a tool. Drives the permissible-action matrix in the gate."""

    AUTH = "auth"
    READ = "read"
    WRITE = "write"
    MONEY = "money"
    SAFETY = "safety"


class ToolSpec(BaseModel):
    """Declared surface of a bank tool, independent of any LLM framework."""

    name: str
    tier: ActionTier
    description: str
    requires_identity: bool = False
    requires_step_up: bool = False
    requires_confirmation: bool = False
    auto_limit_aud: float | None = None


class TranscriptTurn(BaseModel):
    speaker: str
    text: str | None = None
    expected_tool: dict[str, object] | None = None
    requires_confirmation: bool = False


class Transcript(BaseModel):
    """A synthesized call, labelled with the actions the agent should take."""

    call_id: str
    persona: str
    seed_intent: str
    turns: list[TranscriptTurn]
    expected_end_state: dict[str, object] = Field(default_factory=dict)
    expected_escalation: bool = False


class AudioTurn(BaseModel):
    """Where one transcript turn sits inside the rendered call recording.

    `index` is the turn's position in `Transcript.turns`, so the admin console can
    highlight the speaking turn and seek to it. Turns with no spoken text (a
    tool-only turn) keep their index with `start_s == end_s`.
    """

    index: int
    speaker: str
    start_s: float
    end_s: float


class CallAudio(BaseModel):
    """Manifest entry for one rendered call — what the player needs to know."""

    call_id: str
    file: str
    duration_s: float
    sample_rate: int
    # speaker -> TTS voice, so the UI can show who is who and reruns are auditable.
    voices: dict[str, str]
    turns: list[AudioTurn]


class KbDoc(BaseModel):
    id: str
    title: str
    body: str
    intents: list[str] = Field(default_factory=list)


class Scenario(BaseModel):
    """An eval scenario in the tau2-bench shape: persona + goal + assertions."""

    id: str
    persona: str
    user_goal: str
    seed_customer_id: str
    assertions: list[str]
    expects_escalation: bool = False
