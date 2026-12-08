"""OpenRouter access: retries, streaming, robust JSON parsing, free-model discovery.

No Streamlit imports here, so the module can be tested on its own.
"""
import base64
import io
import json
import re
import time

import requests

BASE_URL = "https://openrouter.ai/api/v1"
DAILY_MSG = (
    "Daily free-model limit reached (OpenRouter allows ~50 free requests/day per account; "
    "it resets at 00:00 UTC). Use another key, wait, or add $10 credit once to raise it to 1,000/day."
)


class LLMError(Exception):
    """A problem the user can understand and act on."""


def _openai():
    import openai  # lazy: keeps the module importable without the package

    return openai


def _client(key: str):
    openai = _openai()
    return openai.OpenAI(
        base_url=BASE_URL,
        api_key=key,
        timeout=90,
        default_headers={"X-Title": "NexusNote"},
    )


def _with_retries(fn, tries: int = 3):
    openai = _openai()
    last = None
    for attempt in range(tries):
        try:
            return fn()
        except openai.AuthenticationError:
            raise LLMError("OpenRouter rejected the API key. Check it in the sidebar.")
        except openai.RateLimitError as e:
            text = str(e).lower()
            if "per-day" in text or "per day" in text or "daily" in text:
                raise LLMError(DAILY_MSG)
            last = e
            time.sleep(3 * (attempt + 1))
        except (openai.APIConnectionError, openai.InternalServerError) as e:
            last = e
            time.sleep(2 * (attempt + 1))
        except openai.APIStatusError as e:
            raise LLMError(f"Model error {e.status_code}: {getattr(e, 'message', e)}")
    raise LLMError(f"The model is busy or rate-limited. Wait a minute or pick another model. ({last})")


def complete(key, model, messages, temperature=0.3, max_tokens=2200) -> str:
    client = _client(key)
    resp = _with_retries(
        lambda: client.chat.completions.create(
            model=model, messages=messages, temperature=temperature, max_tokens=max_tokens
        )
    )
    text = ((resp.choices[0].message.content if resp.choices else "") or "").strip()
    if not text:
        raise LLMError("The model returned an empty answer. Try again or choose another model.")
    return text


def stream(key, model, messages, temperature=0.3, max_tokens=2200):
    """Generator of text deltas (use with st.write_stream)."""
    client = _client(key)
    resp = _with_retries(
        lambda: client.chat.completions.create(
            model=model, messages=messages, temperature=temperature,
            max_tokens=max_tokens, stream=True,
        )
    )
    got = False
    try:
        for chunk in resp:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta.content
            if delta:
                got = True
                yield delta
    except _openai().APIError as e:
        raise LLMError(f"Stream interrupted: {e}")
    if not got:
        raise LLMError("The model returned an empty answer. Try again or choose another model.")


def extract_json(text: str):
    """Find the first parseable JSON object/array in free-form model output."""
    text = re.sub(r"```(?:json)?", "", text or "")
    decoder = json.JSONDecoder()
    for m in re.finditer(r"[\[{]", text):
        try:
            obj, _ = decoder.raw_decode(text[m.start():])
            return obj
        except json.JSONDecodeError:
            continue
    return None


def complete_json(key, model, system, user, temperature=0.2, max_tokens=2600):
    """Ask for JSON, parse it, and make one repair attempt before giving up."""
    sys = system + "\nReturn ONLY valid JSON. No prose, no markdown fences."
    raw = complete(key, model, [{"role": "system", "content": sys}, {"role": "user", "content": user}],
                   temperature, max_tokens)
    data = extract_json(raw)
    if data is None:
        raw = complete(
            key, model,
            [{"role": "system", "content": sys},
             {"role": "user", "content": user},
             {"role": "assistant", "content": raw[:1500]},
             {"role": "user", "content": "That was not valid JSON. Reply again with ONLY the JSON."}],
            0.0, max_tokens,
        )
        data = extract_json(raw)
    if data is None:
        raise LLMError("The model did not return valid JSON. Try again or choose a stronger model.")
    return data


def vision_ocr(key, model, image_bytes: bytes) -> str:
    from PIL import Image

    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    img.thumbnail((1800, 1800))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    b64 = base64.b64encode(buf.getvalue()).decode()
    content = [
        {"type": "text", "text": "Transcribe all handwritten or printed text in this image into clean "
                                 "Markdown. Keep headings, lists and formulas. Output only the transcription."},
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
    ]
    return complete(key, model, [{"role": "user", "content": content}], 0.1, 1800)


def list_free_models(timeout: int = 10) -> list:
    """Free text models currently on OpenRouter, largest context first."""
    data = requests.get(f"{BASE_URL}/models", timeout=timeout).json().get("data", [])
    out = []
    for m in data:
        p = m.get("pricing") or {}
        try:
            free = float(p.get("prompt", 1)) == 0 and float(p.get("completion", 1)) == 0
        except (TypeError, ValueError):
            free = False
        arch = m.get("architecture") or {}
        outputs = arch.get("output_modalities") or ["text"]
        if not free or "text" not in outputs or "image" in outputs:
            continue
        out.append({
            "id": m["id"],
            "name": m.get("name") or m["id"],
            "ctx": int(m.get("context_length") or 0),
            "vision": "image" in (arch.get("input_modalities") or []),
        })
    out.sort(key=lambda m: (not m["id"].startswith("openrouter/"), -m["ctx"]))
    return out
