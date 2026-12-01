import json
import os
import re
import time

from google import genai
from google.genai import types
from dotenv import load_dotenv

load_dotenv()


def ask_llm(prompt: str, retries: int = 2, json_mode: bool = False) -> str:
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
