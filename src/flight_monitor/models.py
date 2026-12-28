from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from itertools import product
from typing import Iterator, Literal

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


@dataclass
class FlightOffer:
    airlines: list[str]
    legs: list[FlightLeg]
    price_cny: float
    total_duration_minutes: int
    is_best: bool = False

    @property
    def flight_numbers(self) -> list[str]:
        return [leg.flight_number for leg in self.legs]

    @property
    def stops(self) -> int:
        return max(0, len(self.legs) - 1)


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


@dataclass(frozen=True)
class Alert:
    tier: Tier
    price_cny: float
    alerted_at: datetime
