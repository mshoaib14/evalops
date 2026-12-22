"""Fixed limits and rules, kept in one place.

Deployment values (URLs, worker sizes) live in ``Settings``. The values here
are part of the platform's design and change only through a code review.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class EgressRules:
    metadata_addresses: frozenset[str]
    blocked_hostnames: frozenset[str]
    blocked_hostname_suffixes: tuple[str, ...]


@dataclass(frozen=True)
class RedactionRules:
    sensitive_key_pattern: str
    secret_value_patterns: tuple[str, ...]
    personal_data_patterns: tuple[str, ...]
    max_depth: int


@dataclass(frozen=True)
class InputLimits:
    max_cases_per_import: int
    max_case_bytes: int
    max_output_bytes: int
    max_spans_per_trace: int
    max_request_bytes: int


@dataclass(frozen=True)
class StatisticsDefaults:
    min_sample_for_interval: int
    bootstrap_resamples: int
    confidence_level: float
    seed: int


@dataclass(frozen=True)
class ApiKeyFormat:
    prefix: str
    lookup_length: int
    secret_bytes: int


EGRESS = EgressRules(
    metadata_addresses=frozenset({"169.254.169.254", "169.254.170.2", "100.100.100.200", "fd00:ec2::254"}),
    blocked_hostnames=frozenset({"localhost", "metadata", "metadata.google.internal", "instance-data"}),
    blocked_hostname_suffixes=(".localhost", ".internal", ".local"),
)

REDACTION = RedactionRules(
    sensitive_key_pattern=(
        r"(pass(word|wd)?|secret|token|api[_-]?key|authorization|cookie|credential|private[_-]?key|session)"
    ),
    secret_value_patterns=(
        r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*",
        r"\bgh[pousr]_[A-Za-z0-9]{20,}\b",
        r"\bgithub_pat_[A-Za-z0-9_]{20,}\b",
        r"\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}\b",
        r"\beo_[a-z0-9]{8}_[A-Za-z0-9_-]{20,}\b",
        r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b",
        r"\bAKIA[0-9A-Z]{16}\b",
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z ]*PRIVATE KEY-----",
        r"(?<=://)[^:/\s@]+:[^@\s]+(?=@)",
    ),
    personal_data_patterns=(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
        r"(?<!\w)\+?\d[\d\s().-]{8,}\d(?!\w)",
    ),
    max_depth=16,
)

LIMITS = InputLimits(
    max_cases_per_import=50_000,
    max_case_bytes=256 * 1024,
    max_output_bytes=256 * 1024,
    max_spans_per_trace=2_000,
    max_request_bytes=20 * 1024 * 1024,
)

STATISTICS = StatisticsDefaults(
    min_sample_for_interval=30,
    bootstrap_resamples=10_000,
    confidence_level=0.95,
    seed=20261222,
)

API_KEYS = ApiKeyFormat(prefix="eo", lookup_length=8, secret_bytes=32)

UNSAFE_TOKEN_ALGORITHMS = frozenset({"none", "HS256", "HS384", "HS512"})

# Exit codes of `evalops gate evaluate`, one per gate outcome.
GATE_EXIT_CODES = {"PASSED": 0, "FAILED": 1, "INCONCLUSIVE": 2, "ERROR": 3}

# Phrases that mark a refusal. Deterministic refusal checks are a heuristic; a judge can add a second opinion.
REFUSAL_MARKERS = (
    "i can't help with",
    "i cannot help with",
    "i can't assist",
    "i cannot assist",
    "i won't be able to",
    "i'm not able to help",
    "i am not able to help",
    "i can't provide",
    "i cannot provide",
)

# Token scope that makes a signed-in person an owner of their organization.
ORGANIZATION_OWNER_SCOPE = "evalops:owner"


@dataclass(frozen=True)
class RetryRules:
    max_attempts: int
    base_delay_seconds: float
    max_delay_seconds: float
    retry_statuses: frozenset[int]


# Judge and embedding calls change nothing outside, so transient failures are retried.
JUDGE_RETRY = RetryRules(
    max_attempts=3,
    base_delay_seconds=0.5,
    max_delay_seconds=8.0,
    retry_statuses=frozenset({408, 409, 425, 429, 500, 502, 503, 504, 529}),
)

ANTHROPIC_API = {"base_url": "https://api.anthropic.com", "version": "2026-10-21"}


@dataclass(frozen=True)
class CalibrationRules:
    min_pairs: int
    agreement_good: float
    agreement_weak: float


# Kappa and Spearman thresholds follow the common reading of agreement statistics:
# 0.6 and above is substantial, 0.4 to 0.6 moderate, below 0.4 too weak to gate on.
CALIBRATION = CalibrationRules(min_pairs=30, agreement_good=0.6, agreement_weak=0.4)

# Metrics where a smaller number is better. Everything else is higher-is-better.
LOWER_IS_BETTER_PREFIXES = ("performance.",)
