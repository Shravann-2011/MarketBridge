"""Manual check that Gemini is configured. Run: python backend/scripts/check_gemini.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/

import os
from dotenv import load_dotenv
from agents.creative_agent import creative_agent

load_dotenv()

def check_gemini():
    print("🧪 Testing Gemini Integration...")
    print(f"API Key present: {'Yes' if os.getenv('GEMINI_API_KEY') else 'No'}")
    
    result = creative_agent("Create a premium campaign", "Wireless Headphones")
    print(f"\n📊 Result:\n{result}")

if __name__ == "__main__":
    check_gemini()
