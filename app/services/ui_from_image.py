import os

from google import genai
from google.genai import types

from app.services.llm import extract_json

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")

PROMPT = (
    "You are a senior frontend engineer. Look at this UI design screenshot and rebuild it as code.\n"
    "Rules:\n"
    "- One self-contained HTML file: inline CSS in a style tag, no external libraries, no CDN links, no images.\n"
    "- Reproduce the layout, spacing, colours, typography and component shapes as closely as you can.\n"
    "- Use plain semantic HTML. Keep class names short and readable.\n"
    "- Draw icons with inline SVG or CSS shapes, never an image file.\n"
    "- Responsive: the layout must not break below 700px.\n"
    'Return ONLY valid JSON with three keys: "title" (short page name), "html" (the full HTML document as a string) '
    'and "notes" (max 3 short lines about anything you had to guess).'
)


def ui_from_image(image_bytes: bytes, mime_type: str = "image/png") -> dict:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set in .env")
    client = genai.Client(api_key=api_key)
    part = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.2,
    )
    response = client.models.generate_content(
        model=MODEL, contents=[PROMPT, part], config=config
    )
    data = extract_json(response.text or "")
    html = str(data.get("html") or "")
    if not html.strip():
        raise ValueError("The model did not return HTML")
    return {
        "title": str(data.get("title") or "Generated UI")[:120],
        "html": html,
        "notes": [str(n) for n in (data.get("notes") or [])][:5],
    }
