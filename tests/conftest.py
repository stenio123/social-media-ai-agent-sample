import os

# Provide dummy credentials so agent.py can be imported without real API keys
os.environ.setdefault("OPENROUTER_API_KEY", "test-key")
os.environ.setdefault("TAVILY_API_KEY", "test-key")
os.environ.setdefault("RESEND_API_KEY", "test-key")
os.environ.setdefault("EMAIL_FROM", "sender@example.com")
os.environ.setdefault("EMAIL_TO", "recipient@example.com")
