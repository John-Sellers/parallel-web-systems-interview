"""Load credentials, build Search inputs, and make one request."""  # Parallel API helpers.

import os  # Environment variables.

import requests  # HTTP requests.
from dotenv import load_dotenv  # Load the chosen local credential file.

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


def search(  # Execute one Search request with no retry loop.
    client: requests.Session, key: str, payload: dict,  # Session, credential, and inputs.
) -> dict:  # Return the complete decoded response.
    response = client.post(  # Use the reusable session.
        ENDPOINT,  # Search API address.
        headers={"x-api-key": key},  # Request-local authentication.
        json=payload,  # JSON request body.
        timeout=30,  # Connect/read timeout, in seconds.
        allow_redirects=False,  # Return redirects instead of following them.
    )  # End the single request.
    if not 200 <= response.status_code < 300:  # Require HTTP success.
        detail = response.text.replace(key, "[REDACTED]")[:800]  # Safe, bounded diagnostic.
        raise RuntimeError(f"HTTP {response.status_code}: {detail}")  # Record stage failure.
    data = response.json()  # Invalid JSON raises ValueError.
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):  # Shape check.
        raise ValueError("Expected a response object with a results list.")  # Reject bad data.
    return data  # Preserve results, usage, and warnings.
