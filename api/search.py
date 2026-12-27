"""Load credentials, build Search inputs, and make one request."""  # Parallel API helpers.

import os  # Environment variables.

import requests  # HTTP requests.
from dotenv import load_dotenv  # Load the chosen local credential file.

from api.http import post_json  # Shared pacing and limited retries for temporary failures.

ENDPOINT = "https://api.parallel.ai/v1/search"  # Parallel Search endpoint.


def api_key(name: str = "PARALLEL_API_KEY") -> str:  # Load a named credential.
    load_dotenv(".env.example")  # Existing environment values take precedence.
    key = os.getenv(name)  # Read the requested Parallel or OpenAI credential.
    if not key:  # Reject missing credentials before making paid calls.
        raise ValueError(f"Set {name} in .env.example.")  # Show the configuration fix.
    return key  # Never print or save it.


def build_request(  # Whitelist inputs; do not send grading labels to Search.
    case: dict,  # One customer scenario.
    mode: str,  # Search configuration being compared.
    k: int,  # Maximum result count.
    max_chars: int,  # Total excerpt-character budget.
) -> dict:  # Return JSON-ready Search inputs.
    return {  # Preserve the same authored queries across modes.
        "objective": case["objective"],  # Information the customer needs.
        "search_queries": case["search_queries"],  # Short keyword queries.
        "mode": mode,  # Search mode under evaluation.
        "max_chars_total": max_chars,  # Excerpt budget.
        "advanced_settings": {"max_results": k},  # Correctly nested result limit.
    }  # End payload.


def search(  # Execute Search with bounded retries for temporary API failures.
    client: requests.Session, key: str, payload: dict,  # Session, credential, and inputs.
    trace: dict | None = None,  # The runner saves each HTTP attempt in this record.
) -> dict:  # Return the complete decoded response.
    trace = trace if trace is not None else {}  # Keep the small standalone helper usable.
    try:  # Remove echoed credentials from errors before returning to the caller.
        data = post_json(  # Every worker shares Search's pace and rate-limit waits.
            client, ENDPOINT, {"x-api-key": key}, payload, 30, "parallel", trace,  # HTTP inputs.
        )  # Preserve every retry in the supplied trace.
    except RuntimeError as exc:  # Provider text can sometimes echo request values.
        raise RuntimeError(str(exc).replace(key, "[REDACTED]")) from None  # Safe diagnostic.
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):  # Shape check.
        raise ValueError("Expected a response object with a results list.")  # Reject bad data.
    return data  # Preserve results, usage, and warnings.
