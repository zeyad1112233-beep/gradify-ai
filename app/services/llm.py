import os

from google import genai
from dotenv import load_dotenv

load_dotenv()

def ask_llm(prompt: str) -> str:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set in .env")

    client = genai.Client(api_key=api_key)
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
    response = client.models.generate_content(model=model, contents=prompt)
    return response.text