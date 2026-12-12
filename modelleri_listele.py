"""API anahtarınla kullanabileceğin Gemini modellerini listeler (.env'deki GEMINI_MODEL için)."""
from google import genai

from lotus import config

client = genai.Client(api_key=config.GEMINI_API_KEY)
for m in client.models.list():
    if "generateContent" in (m.supported_actions or []):
        print(m.name.removeprefix("models/"))
