"""Share rate limits across workers and retry temporary API failures."""  # HTTP helpers.

import json  # Estimate text size before a model call.
import math  # Round the text estimate up.
from email.utils import parsedate_to_datetime  # Retry-After can contain an HTTP date.
from random import uniform  # Spread retries out instead of waking every worker together.
from threading import Lock  # Protect shared timing across worker threads.
from time import monotonic, sleep, time  # Monotonic scheduling and HTTP-date conversion.

import requests  # Preserve the project's chosen HTTP client.

from utils.logger import logger  # Use Python logging for waits and retries.

MAX_ATTEMPTS = 3  # The first call plus at most two retries per API step.
MAX_RETRY_WAIT = 60.0  # Stop rather than retry early if an API asks for a longer wait.
RETRY_STATUSES = {408, 409, 429, 500, 502, 503, 504}  # Temporary HTTP failures.


class RateLimit:  # One shared pace and cooldown for a service or model.
    def __init__(self) -> None:  # Start safely, then learn account limits from response headers.
        self.lock = Lock()  # Only one worker can reserve the next start at a time.
        self.last_start = float("-inf")  # Let the first request start right away.
        self.last_tokens = 0  # Space the next start by the previous request's reserved budget.
        self.pause_until = 0.0  # A rate-limit response pauses all workers using this model.
        self.requests_per_minute = 600.0  # Starting pace when headers have not arrived yet.
        self.tokens_per_minute = 100_000.0  # Conservative guess, replaced by API headers.

    def wait(self, tokens: int) -> float:  # Other workers can update limits while this one waits.
        started = monotonic()  # Record waiting separately from the HTTP call.
        while True:  # Recheck shared limits after another worker receives a response.
            with self.lock:  # Reserve starts together across every worker.
                gap = max(  # Estimated text and request limits both matter.
                    60 / self.requests_per_minute,  # Request-based minimum spacing.
                    60 * self.last_tokens / self.tokens_per_minute,  # Previous text budget.
                )  # End minimum gap calculation.
                ready = max(self.last_start + gap / 0.85, self.pause_until)  # Leave 15% room.
                delay = ready - monotonic()  # Wait for the pace or a shared cooldown.
                if delay <= 0:  # This worker can send its request now.
                    self.last_start = monotonic()  # Reserve before releasing the lock.
                    self.last_tokens = tokens  # Reserve estimated input and maximum output.
                    return monotonic() - started  # Include queue time in the saved record.
            sleep(min(delay, 0.25))  # Keep the lock and async event loop free.

    def update(self, headers: dict) -> None:  # Learn the limits the API actually reports.
        with self.lock:  # Workers read these numbers when they reserve a start.
            for name, attribute in (  # Models can have different request and token limits.
                ("x-ratelimit-limit-requests", "requests_per_minute"),  # Request allowance.
                ("x-ratelimit-limit-tokens", "tokens_per_minute"),  # Token allowance.
            ):  # End known headers.
                try:  # Missing or malformed headers keep the current safe value.
                    value = float(headers.get(name, ""))  # Header text to a number.
                    if math.isfinite(value) and value > 0:  # Reject invalid limits.
                        setattr(self, attribute, value)  # Use this account's limit.
                except (ValueError, TypeError):  # Headers are optional.
                    pass  # Keep the previous value.

    def pause(self, seconds: float) -> None:  # Share a cooldown for this service or model.
        with self.lock:  # Older responses cannot shorten a newer cooldown.
            self.pause_until = max(self.pause_until, monotonic() + seconds)  # Wait deadline.


limits: dict[str, RateLimit] = {}  # One limiter per service/model for this process.
limits_lock = Lock()  # Workers may request the same limiter at once.


def limiter_for(scope: str) -> RateLimit:  # Answer and judge calls share a model's allowance.
    with limits_lock:  # Create the limiter exactly once.
        if scope not in limits:  # First call for this service or model.
            limits[scope] = RateLimit()  # Later calls reuse its pace and cooldown.
        return limits[scope]  # Keep unrelated model limits separate.


def retry_delay(headers: dict, attempt: int) -> float:  # Follow API instructions when present.
    for name, divisor in (("retry-after-ms", 1000), ("retry-after", 1)):  # Preferred order.
        value = headers.get(name)  # Names are normalized to lowercase by the caller.
        try:  # APIs may supply seconds, milliseconds, or an HTTP date.
            seconds = float(value) / divisor  # Numeric delay.
        except (ValueError, TypeError):  # Try the HTTP-date form for Retry-After.
            try:  # A malformed date falls back to ordinary backoff.
                seconds = parsedate_to_datetime(value).timestamp() - time()  # Date to delay.
            except (ValueError, TypeError, OverflowError):  # Missing or invalid header.
                continue  # Try the next header.
        if math.isfinite(seconds) and seconds >= 0:  # Ignore invalid or past delays.
            return seconds  # Never retry before the API's requested time.
    return min(2 ** (attempt - 1), 8) + uniform(0, 0.5)  # Small backoff with jitter.


def post_json(  # Centralize pacing and bounded retries for both API services.
    client: requests.Session, url: str, headers: dict, payload: dict,  # HTTP request inputs.
    timeout: int | tuple, scope: str, trace: dict,  # Timeout, service/model, and saved history.
) -> dict:  # Return decoded data, or raise after a permanent/exhausted failure.
    limiter = limiter_for(scope)  # All workers using this model share its pace.
    tokens = 0  # Search has a request allowance rather than a model-token allowance.
    if scope != "parallel":  # This estimate is for pacing only, never billing.
        tokens = math.ceil(len(json.dumps(payload).encode("utf-8")) / 3)  # Rough input size.
        tokens += payload.get("max_completion_tokens", 0)  # Reserve the full output budget.
    trace["attempts"] = []  # HTTP retries are separate from the three question repeats.
    for attempt in range(1, MAX_ATTEMPTS + 1):  # Never retry forever.
        waited = limiter.wait(tokens)  # Include pacing and shared rate-limit waits.
        record = {"wait_seconds": round(waited, 4)}  # No credentials in this record.
        trace["attempts"].append(record)  # Preserve failures even if a later call succeeds.
        started = monotonic()  # HTTP time is separate from queue time.
        response_headers = {}  # Network errors do not provide headers.
        try:  # Network errors may be temporary, with unknown billing.
            response = client.post(  # Authentication stays out of saved request bodies.
                url, headers=headers, json=payload, timeout=timeout,  # HTTP arguments.
                allow_redirects=False,  # Do not forward credentials to another address.
            )  # End HTTP call.
            response_headers = {  # Normalize names without saving arbitrary headers.
                str(k).lower(): str(v) for k, v in response.headers.items()  # Header names.
            }  # End normalized headers.
            limiter.update(response_headers)  # Learn limits for subsequent calls.
            try:  # Preserve error bodies and successful token usage.
                body = response.json()  # Parse once per HTTP attempt.
            except ValueError:  # Keep a short diagnostic for non-JSON errors.
                body = {"body": response.text[:800]}  # Bounded provider text.
            record.update(status=response.status_code, response=body)  # Every response.
            record["request_id"] = response_headers.get("x-request-id")  # Provider trace ID.
            record["rate_limits"] = {  # Save reported limits and waits for later review.
                name: value for name, value in response_headers.items()  # Safe header values.
                if name.startswith("x-ratelimit-") or name in {  # No arbitrary headers.
                    "retry-after", "retry-after-ms", "x-should-retry",  # Retry guidance.
                }  # End safe header names.
            }  # End rate-limit metadata.
            trace["response"] = body  # Preserve the final response for existing readers.
            if 200 <= response.status_code < 300:  # The caller validates output shape.
                return body  # A successful HTTP call does not need another attempt.
            detail = body.get("error", body) if isinstance(body, dict) else body  # Error text.
            error = RuntimeError(  # Preserve status and scope for step-level diagnostics.
                f"{scope} HTTP {response.status_code}: {str(detail)[:800]}",  # Bounded text.
            )  # End provider error.
            code = detail.get("code") if isinstance(detail, dict) else None  # Billing errors.
            retry = response.status_code in RETRY_STATUSES  # Temporary HTTP failures only.
            retry = retry and code not in {  # Billing problems require user action.
                "insufficient_quota", "billing_hard_limit_reached",  # Do not waste calls.
            }  # End permanent billing errors.
            retry = retry and (  # Follow an explicit instruction not to retry.
                response_headers.get("x-should-retry", "").lower() != "false"  # Server hint.
            )  # End retry policy.
        except (requests.Timeout, requests.ConnectionError) as exc:  # Temporary network errors.
            error, retry = exc, True  # Keep the original error if all retries fail.
            record["error"] = str(exc)  # The final writer removes echoed credentials.
        finally:  # Keep timing for both successful and failed calls.
            record["http_seconds"] = round(monotonic() - started, 4)  # Exclude queue time.
        if not retry:  # Permanent failures will not improve by waiting.
            raise error  # Keep the failed test in the final score.
        delay = retry_delay(response_headers, attempt)  # Prefer the API's requested delay.
        delay += uniform(0, 0.25)  # Spread starts after a shared cooldown.
        limiter.pause(delay)  # All workers using this model respect the wait.
        if attempt == MAX_ATTEMPTS or delay > MAX_RETRY_WAIT:  # Exhausted or too long.
            raise error  # Stop this step; sibling calls still respect the shared cooldown.
        record["retry_wait_seconds"] = round(delay, 4)  # Make retries visible in saved data.
        logger.warning(  # Never log provider bodies or credentials here.
            "%s is busy; retry %s/%s after at least %.2fs", scope,  # Service/model.
            attempt + 1, MAX_ATTEMPTS, delay,  # Bounded count and minimum wait.
        )  # The logger supplies the original test index.
