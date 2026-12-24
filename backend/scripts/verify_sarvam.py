import json
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv
from sarvamai import SarvamAI


def _mask_key(key: str) -> str:
    if len(key) <= 7:
        return "***"
    return f"{key[:3]}...{key[-4:]}"


def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    load_dotenv(repo_root / ".env")

    api_key = os.getenv("SARVAM_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY is not set in environment or .env")

    print(f"Loaded SARVAM_API_KEY ({_mask_key(api_key)})")

    # 1. SDK chat completion ping with model="sarvam-105b"
    print("\n--- 1. SarvamAI SDK: chat.completions (model='sarvam-105b') ---")
    client = SarvamAI(api_subscription_key=api_key)
    try:
        raw_resp = client.chat.with_raw_response.completions(
            model="sarvam-105b",
            messages=[{"role": "user", "content": "Reply with only: Kharcha ready"}],
            reasoning_effort="low",
            max_tokens=256,
            temperature=0.0,
        )
        print(f"HTTP Status: {raw_resp.status_code}")
        msg = raw_resp.data.choices[0].message
        print(f"Reply: {msg.content!r} (finish_reason={raw_resp.data.choices[0].finish_reason})")
    except Exception as exc:
        status_code = getattr(exc, "status_code", "N/A")
        body = getattr(exc, "body", str(exc))
        print(f"FAIL | HTTP Status: {status_code} | Detail: {body}")

    headers = {"api-subscription-key": api_key}

    # 2. Availability check: GET https://api.sarvam.ai/v2/models
    print("\n--- 2. GET https://api.sarvam.ai/v2/models ---")
    with httpx.Client(timeout=15.0) as http:
        try:
            r_models = http.get("https://api.sarvam.ai/v2/models", headers=headers)
            print(f"HTTP Status: {r_models.status_code}")
            try:
                data = r_models.json()
                if isinstance(data, dict) and "data" in data:
                    model_ids = [m.get("id", m) for m in data["data"]]
                    print(f"Models ({len(model_ids)}): {model_ids}")
                else:
                    print(f"Body: {json.dumps(data, ensure_ascii=False)[:600]}")
            except Exception:
                print(f"Body: {r_models.text[:600]}")
        except Exception as exc:
            print(f"FAIL | Error: {exc}")

        # 3. Tiny 1-choice ping to POST https://api.sarvam.ai/v2/systemone (model="sarvam-prism")
        print("\n--- 3. POST https://api.sarvam.ai/v2/systemone (model='sarvam-prism') ---")
        payload = {
            "model": "sarvam-prism",
            "state": "Student has safe_to_spend=2000 and wants to buy headphones for 2500.",
            "questions": {
                "verdict": {
                    "type": "choice",
                    "criteria": {
                        "BUY": "Affordable within safe_to_spend",
                        "WAIT": "Exceeds safe_to_spend; delay or cool off",
                        "AVOID": "Severely unaffordable",
                    },
                }
            },
        }
        try:
            r_prism = http.post(
                "https://api.sarvam.ai/v2/systemone",
                headers=headers,
                json=payload,
            )
            print(f"HTTP Status: {r_prism.status_code}")
            try:
                print(f"Body: {json.dumps(r_prism.json(), ensure_ascii=False)[:600]}")
            except Exception:
                print(f"Body: {r_prism.text[:600]}")
        except Exception as exc:
            print(f"FAIL | Error: {exc}")


if __name__ == "__main__":
    main()
