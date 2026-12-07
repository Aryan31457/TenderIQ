import base64
import os
import re
from typing import Optional
import urllib3

from config import (
    AI_PROVIDER,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    VLM_BASE,
    VLM_KEY,
    VLM_MODEL,
    VLM_MAX_TOKENS,
    VLM_TIMEOUT,
    VLM_DISABLE_THINKING,
    VLM_VERIFY_SSL,
    QWEN_API_KEY,
)

# Optional Gemini import
try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
    types = None

def _solve_with_gemini(screenshot_path: str, log) -> str:
    """Solves CAPTCHA using Google Gemini Vision API."""
    if not GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY is not set.")
    if genai is None:
        raise ImportError("google-genai package is not installed.")

    prompt_text = (
        "Read the alphanumeric text inside this CAPTCHA image accurately.\n"
        "IMPORTANT: This CAPTCHA is strictly CASE-SENSITIVE. Preserve the exact"
        " uppercase and lowercase casing for every character.\n"
        "Return ONLY the exact characters of the code with no spaces, quotes, punctuation, or filler."
    )

    client = genai.Client(
        api_key=GEMINI_API_KEY,
        http_options=types.HttpOptions(timeout=25000),
    )
    with open(screenshot_path, "rb") as f:
        image_bytes = f.read()

    part = types.Part.from_bytes(data=image_bytes, mime_type="image/png")
    candidate_models = [GEMINI_MODEL or "gemini-3-flash-preview", "gemini-3.8-flash", "gemini-3.1-flash-lite"]

    for model_name in candidate_models:
        try:
            log(f"Querying Gemini vision model ({model_name})...")
            response = client.models.generate_content(
                model=model_name,
                contents=[part, prompt_text],
            )
            raw = (response.text or "").strip()
            if ":" in raw:
                raw = raw.split(":")[-1]
            cleaned = re.sub(r"[^a-zA-Z0-9]", "", raw.strip())
            if cleaned:
                return cleaned
        except Exception as e:
            log(f"Gemini model '{model_name}' error: {e}. Trying next...")
            if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e) or "quota" in str(e).lower():
                log("Gemini daily quota exhausted. Aborting Gemini attempts.")
                return ""
    return ""

def _solve_with_vllm(screenshot_path: str, log) -> str:
    """Solves CAPTCHA using Qwen vLLM OpenAI-compatible endpoint."""
    import requests

    if not VLM_VERIFY_SSL:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    api_key = VLM_KEY or QWEN_API_KEY
    endpoint = (VLM_BASE or "https://reportspp.hitpa.co.in/api/vllm/v1").rstrip("/")
    if not endpoint.endswith("/chat/completions"):
        endpoint = f"{endpoint}/chat/completions"

    with open(screenshot_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")

    prompt_text = (
        "Read the alphanumeric text inside this CAPTCHA image accurately.\n"
        "IMPORTANT: This CAPTCHA is strictly CASE-SENSITIVE. Preserve the exact"
        " uppercase and lowercase casing for every character.\n"
        "Return ONLY the exact characters of the code with no spaces, quotes, punctuation, or filler."
    )

    payload = {
        "model": VLM_MODEL or "qwen3.5-vl",
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    {"type": "text", "text": prompt_text}
                ]
            }
        ],
        "max_tokens": VLM_MAX_TOKENS or 1200,
        "temperature": 0.01,
    }
    if VLM_DISABLE_THINKING:
        payload["chat_template_kwargs"] = {"enable_thinking": False}

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    log(f"Querying Qwen vLLM endpoint ({endpoint}, model={VLM_MODEL})...")
    timeout = min(VLM_TIMEOUT, 60) if VLM_TIMEOUT else 30
    res = requests.post(endpoint, headers=headers, json=payload, timeout=timeout, verify=VLM_VERIFY_SSL)
    res.raise_for_status()
    data = res.json()

    choices = data.get("choices", [])
    if not choices:
        raise ValueError("vLLM response contains no choices.")

    msg = choices[0].get("message", {})
    raw = msg.get("content") or ""

    # Fallback to reasoning tokens if thinking mode was on or content was None
    if not raw.strip() and msg.get("reasoning"):
        reasoning = msg.get("reasoning", "")
        tokens = re.findall(r"['\"]([a-zA-Z0-9]{4,8})['\"]", reasoning)
        if tokens:
            raw = tokens[-1]
        else:
            raw = reasoning.strip()

    if ":" in raw:
        raw = raw.split(":")[-1]
    cleaned = re.sub(r"[^a-zA-Z0-9]", "", raw.strip())
    return cleaned

def solve_captcha_with_ai(
    page,
    captcha_img_selector: str = "img#captchaImage, img[id*='captcha' i], img[src*='captcha']",
    log_callback=None
) -> str:
    """
    Captures the CAPTCHA image element and queries Gemini / Qwen Vision
    with automated failover to solve case-sensitive alphanumeric codes in ~2 seconds.
    """
    def log(msg):
        if log_callback:
            log_callback(msg)
        print(f"[CAPTCHA] {msg}")

    log("Capturing screenshot of CAPTCHA element...")
    captcha_element = page.locator(captcha_img_selector).first
    import uuid
    screenshot_path = f"temp_master_captcha_{uuid.uuid4().hex[:8]}.png"

    try:
        captcha_element.screenshot(path=screenshot_path, timeout=10000)
        # Upscale small CAPTCHA images (3x) to improve OCR/VLM character accuracy
        try:
            from PIL import Image, ImageEnhance
            with Image.open(screenshot_path) as im:
                im_rgb = im.convert("RGB")
                w, h = im_rgb.size
                if w < 300:
                    im_rgb = im_rgb.resize((w * 3, h * 3), Image.Resampling.LANCZOS)
                im_rgb = ImageEnhance.Contrast(im_rgb).enhance(1.35)
                im_rgb.save(screenshot_path)
        except Exception:
            pass
    except Exception as e:
        log(f"Failed to capture CAPTCHA screenshot: {e}")
        return ""

    solved_text = ""

    # Determine fallback order
    provider = (AI_PROVIDER or "auto").lower()
    if provider in ("qwen", "vllm"):
        providers = ["vllm", "gemini"]
    elif provider in ("gemini", "auto"):
        providers = ["gemini", "vllm"]
    elif provider in ("qwen_only", "vllm_only"):
        providers = ["vllm"]
    elif provider == "gemini_only":
        providers = ["gemini"]
    else:
        providers = ["gemini", "vllm"]

    try:
        for p in providers:
            try:
                if p == "gemini" and GEMINI_API_KEY:
                    solved_text = _solve_with_gemini(screenshot_path, log)
                    if solved_text:
                        log(f"Solved CAPTCHA with Gemini: '{solved_text}'")
                        break
                elif p == "vllm" and (VLM_BASE or VLM_KEY or QWEN_API_KEY):
                    solved_text = _solve_with_vllm(screenshot_path, log)
                    if solved_text:
                        log(f"Solved CAPTCHA with Qwen vLLM: '{solved_text}'")
                        break
            except Exception as e:
                log(f"Provider '{p}' failed: {e}. Trying next fallback...")
    finally:
        if os.path.exists(screenshot_path):
            try:
                os.remove(screenshot_path)
            except Exception:
                pass

    return solved_text
