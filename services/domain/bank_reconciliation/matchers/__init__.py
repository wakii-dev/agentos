"""Bank reconciliation matchers registry."""
from .date_window import DateWindowMatcher
from .exact import ExactMatcher
from .fuzzy import FuzzyMatcher
from .manual import ManualMatcher
from .partial import PartialMatcher
from .reference import ReferenceMatcher

MATCHERS: dict[str, type] = {
    "exact": ExactMatcher,
    "fuzzy": FuzzyMatcher,
    "reference": ReferenceMatcher,
    "date_window": DateWindowMatcher,
    "partial": PartialMatcher,
    "manual": ManualMatcher,
}
