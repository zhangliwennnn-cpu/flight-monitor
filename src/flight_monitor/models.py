from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from itertools import product
from typing import Iterator, Literal

from .airports import CITIES

Tier = Literal["BUY", "WATCH", "WAIT"]
LABELS = {"BUY": "🔥 建议立即核价购买", "WATCH": "👀 值得重点盯盘", "WAIT": "⏳ 价格偏高继续观望"}


@dataclass(frozen=True)
class Route:
    origin: str
    destination: str
    depart_date: str
    return_date: str | None = None

    def __str__(self) -> str:
        dates = self.depart_date + (f" / {self.return_date}" if self.return_date else "")
        return f"{dates} {self.origin}→{self.destination}"


@dataclass
class WatchItem:
    id: str
    name: str
    origins: list[str]
    destinations: list[str]
    date_start: date
    date_end: date
    trip_type: Literal["one-way", "round-trip"] = "one-way"
    stay_days: list[int] = field(default_factory=list)
    cabin: Literal["economy", "premium-economy", "business", "first"] = "economy"
    max_stops: int = 1
    nonstop_only: bool = False
    target_price_cny: float | None = None
    ota_buffer_ratio: float = 1.12
    airport_transfer_cost_cny: dict[str, float] = field(default_factory=dict)
    preferred_airlines: list[str] = field(default_factory=list)
    excluded_airlines: list[str] = field(default_factory=list)
    currency: str = "CNY"
    enabled: bool = True
    notes: str = ""

    avoid_redeye: bool = True
    redeye_start_hour: int = 0
    redeye_end_hour: int = 5
    redeye_override_ratio: float = 0.55
    layover_play_min_hours: float = 6.0
    layover_play_max_hours: float = 24.0
    preferred_layover_cities: list[str] = field(default_factory=list)

    def routes(self, max_dates: int | None = None) -> Iterator[Route]:
        count = (self.date_end - self.date_start).days + 1
        for offset in range(min(count, max_dates or count)):
            day = self.date_start + timedelta(days=offset)
            for src, dst, stay in product(self.origins, self.destinations, self.stay_days or [0]):
                back = (day + timedelta(days=stay)).isoformat() if stay else None
                yield Route(src, dst, day.isoformat(), back)


@dataclass(frozen=True)
class FlightLeg:
    origin_code: str
    origin_name: str
    dest_code: str
    dest_name: str
    dep_date: str
    dep_time: tuple[int, int]
    arr_date: str
    arr_time: tuple[int, int]
    duration_minutes: int
    aircraft: str
    carrier_code: str
    flight_number: str
    airline_name: str

    @property
    def departure(self) -> str:
        return self.dep_date + "T%02d:%02d" % self.dep_time

    @property
    def arrival(self) -> str:
        return self.arr_date + "T%02d:%02d" % self.arr_time


@dataclass(frozen=True)
class Layover:
    airport_code: str
    airport_name: str
    city: str
    arrival: str
    departure: str
    duration_minutes: int
    is_overnight: bool

    @property
    def label(self) -> str:
        return f"{self.city}({self.airport_code}) {self.duration_minutes / 60:.1f}h"


@dataclass(frozen=True)
class TransitPerk:
    provider: str
    kind: Literal["hotel", "meal", "lounge", "airport", "bus"]
    title: str
    detail: str
    booking_tip: str


@dataclass
class FlightOffer:
    airlines: list[str]
    legs: list[FlightLeg]
    price_cny: float
    total_duration_minutes: int
    is_best: bool = False
    is_redeye: bool = False
    perks: list[TransitPerk] = field(default_factory=list)
    # v1 stored endpoint times and flight numbers only.
    legacy_numbers: list[str] | None = None
    legacy_stops: int | None = None

    @property
    def layovers(self) -> list[Layover]:
        stops = []
        for a, b in zip(self.legs, self.legs[1:]):
            delta = datetime.fromisoformat(b.departure) - datetime.fromisoformat(a.arrival)
            stops.append(Layover(a.dest_code, a.dest_name, CITIES.get(a.dest_code, a.dest_name or a.dest_code),
                                 a.arrival, b.departure, int(delta.total_seconds() // 60),
                                 b.dep_date > a.arr_date))
        return stops

    @property
    def flight_numbers(self) -> list[str]:
        return self.legacy_numbers or [leg.flight_number for leg in self.legs]

    @property
    def stops(self) -> int:
        return self.legacy_stops if self.legacy_stops is not None else max(0, len(self.legs) - 1)


@dataclass
class PriceInsights:
    typical_low: float | None = None
    typical_high: float | None = None
    history_points: list[tuple[int, float]] = field(default_factory=list)
    history_min: float | None = None
    history_max: float | None = None
    history_avg: float | None = None
    history_count: int = 0
    google_price_level: str = "unknown"


@dataclass
class RouteSnapshot:
    route: Route
    offers: list[FlightOffer]
    insights: PriceInsights = field(default_factory=PriceInsights)


@dataclass(frozen=True)
class Band:
    low_cny: float
    typical_low_cny: float
    typical_high_cny: float


@dataclass
class EvaluationResult:
    route: Route
    offer: FlightOffer
    insights: PriceInsights
    effective_price_cny: float
    baseline: Band | None
    tier: Tier
    reasons: list[str]
    score: int
    is_redeye: bool = False
    redeye_reason: str = ""
    redeye_penalized: bool = False
    redeye_override: bool = False
    stopover_playable: bool = False
    stopover_summary: str = ""
    preferred_stopover: bool = False
    perks: list[TransitPerk] = field(default_factory=list)


@dataclass
class AirportComparison:
    options: list[EvaluationResult]
    winner: EvaluationResult


@dataclass
class WatchSummary:
    watch: WatchItem
    results: list[EvaluationResult]
    top_dates: list[EvaluationResult]
    nonstop: EvaluationResult | None
    comparison: AirportComparison | None
    best_stopover: EvaluationResult | None = None


@dataclass(frozen=True)
class Alert:
    tier: Tier
    price_cny: float
    alerted_at: datetime
