import json
import os
import re
import time
import urllib.request

from google import genai
from google.genai import types
from dotenv import load_dotenv

load_dotenv()


_gemini_down_until = 0.0


def _gemini(prompt: str, retries: int = 2, json_mode: bool = False) -> str:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set in .env")

    client = genai.Client(api_key=api_key)
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")

    config = None
    if json_mode:
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.2,
        )

    last_error = None
    for attempt in range(retries + 1):
        try:
            response = client.models.generate_content(
                model=model, contents=prompt, config=config
            )
            text = response.text
            if text and text.strip():
                return text
            last_error = RuntimeError("Empty response from LLM")
        except Exception as e:
            last_error = e
        if attempt < retries:
            time.sleep(2 ** attempt)
    raise last_error


def extract_json(raw: str):
    text = raw.strip()
    text = re.sub(r"^```(?:json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    starts = [i for i in (text.find("{"), text.find("[")) if i != -1]
    if not starts:
        raise ValueError("No JSON found in LLM answer")
    start = min(starts)
    end = max(text.rfind("}"), text.rfind("]"))
    return json.loads(text[start:end + 1])


def ask_llm_json(prompt: str, retries: int = 2):
    text = prompt
    last_error = None
    for attempt in range(retries + 1):
        raw = ask_llm(text, retries=1, json_mode=True)
        try:
            return extract_json(raw)
        except Exception as e:
            last_error = e
            text = (
                prompt
                + "\n\nYour previous answer was not valid JSON. "
                "Return ONLY valid JSON, no markdown and no extra text."
            )
    raise ValueError("LLM did not return valid JSON: " + str(last_error))


def _groq(prompt: str, retries: int = 2, json_mode: bool = False) -> str:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not set in .env")
    model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    payload = {"model": model, "temperature": 0.2,
               "messages": [{"role": "user", "content": prompt}]}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    body = json.dumps(payload).encode("utf-8")
    last_error = None
    for attempt in range(retries + 1):
        try:
            request = urllib.request.Request(
                "https://api.groq.com/openai/v1/chat/completions",
                data=body,
                headers={"Authorization": "Bearer " + api_key,
                         "Content-Type": "application/json",
                         "User-Agent": "gradify/1.0"},
            )
            with urllib.request.urlopen(request, timeout=180) as response:
                data = json.loads(response.read().decode("utf-8"))
            text = data["choices"][0]["message"]["content"]
            if text and text.strip():
                return text
            last_error = RuntimeError("Empty response from Groq")
        except Exception as e:
            last_error = e
        if attempt < retries:
            time.sleep(2 ** attempt)
    raise last_error


def _is_quota(error) -> bool:
    m = str(error).lower()
    return ("429" in m or "resource_exhausted" in m or "quota" in m
            or "rate limit" in m)


def ask_llm(prompt: str, retries: int = 2, json_mode: bool = False) -> str:
    global _gemini_down_until
    providers = ["gemini", "groq"]
    if os.getenv("LLM_PROVIDER", "").strip().lower() == "groq":
        providers = ["groq", "gemini"]
    last_error = None
    for name in providers:
        if name == "groq" and not os.getenv("GROQ_API_KEY"):
            continue
        if name == "gemini" and _gemini_down_until > time.time():
            continue
        try:
            if name == "gemini":
                return _gemini(prompt, retries, json_mode)
            return _groq(prompt, retries, json_mode)
        except Exception as error:
            last_error = error
            if name == "gemini" and _is_quota(error):
                _gemini_down_until = time.time() + 300
                print("GEMINI QUOTA: using Groq for 300s")
    if last_error is None:
        raise RuntimeError("No LLM provider available: set GEMINI_API_KEY or GROQ_API_KEY")
    raise last_error
