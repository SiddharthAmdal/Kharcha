from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel


class LateNightLeaksSummary(BaseModel):
    count: int
    total_amount: float
    merchants: List[str]


class RecurringLeakItem(BaseModel):
    merchant: str
    category: str
    occurrences: int
    average_amount: float
    estimated_annual_cost: float


class RecurringLeaksSummary(BaseModel):
    count: int
    estimated_monthly_total: float
    estimated_annual_total: float
    items: List[RecurringLeakItem]


class MicroSpendLeaksSummary(BaseModel):
    count: int
    total_amount: float
    merchants: List[str]


class AnomalyItem(BaseModel):
    transaction_id: str
    merchant: str
    category: str
    amount: float
    direction: Literal["debit", "credit"]
    date: str
    multiplier: float
    reason: str


class SilentLeaksResponse(BaseModel):
    as_of: str
    late_night_spends: LateNightLeaksSummary
    recurring_leaks: RecurringLeaksSummary
    micro_spend_leaks: MicroSpendLeaksSummary
    total_leak_exposure: float
    anomalies: List[AnomalyItem] = []


class RegretItem(BaseModel):
    transaction_id: str
    merchant: str
    amount: float
    category: str
    date: str
    note: Optional[str] = None


class RegretSummaryResponse(BaseModel):
    regret_count: int
    regret_total: float
    regret_rate_pct: float
    top_regret_category: Optional[str] = None
    recent_regrets: List[RegretItem] = []


class FinancialPersonalityResponse(BaseModel):
    archetype_name: str
    tagline: str
    badge_emoji: str
    traits: List[str]
    risk_score: int
    roast_one_liner: str
    language_code: str = "en-IN"
    translation_fallback: bool = False
    fallback_used: bool = False


class ForecastScenarioProjection(BaseModel):
    scenario_key: Literal["current_pace", "cut_leaks", "impulse_shield_zero_regret"]
    label: str
    description: str
    daily_burn_rate: float
    monthly_savings_delta: float
    day_30: float
    day_60: float
    day_90: float
    runway_days: int
    top_goal_name: Optional[str] = None
    top_goal_eta_days: Optional[int] = None
    days_saved_on_goal: int = 0


class FinancialForecastResponse(BaseModel):
    as_of: str
    starting_balance: float
    monthly_allowance: float
    top_goal_name: Optional[str] = None
    top_goal_remaining: float = 0.0
    scenarios: List[ForecastScenarioProjection]


class WeeklyBriefingResponse(BaseModel):
    script: str
    language_code: str = "en-IN"
    translation_fallback: bool = False
    audio_base64: Optional[str] = None
    audio_mime_type: Optional[str] = None
    tts_available: bool = False
    voice_source: Optional[Literal["bulbul", "cloned_voice"]] = None
    fallback_used: bool = False
    digest_payload: Dict[str, Any]
