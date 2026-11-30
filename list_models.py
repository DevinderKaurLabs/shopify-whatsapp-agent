"""Prints the Gemini models your API key can use. Run: python list_models.py"""
import os
from dotenv import load_dotenv
from google import genai

load_dotenv(override=True)
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
for m in client.models.list():
    actions = getattr(m, "supported_actions", None) or []
    if (not actions or "generateContent" in actions) and "flash" in m.name:
        print(m.name.replace("models/", ""))
