"""Test LLM - try different input formats."""
from llm.manager import LLMManager, build_default_chain

mgr = LLMManager(clients=build_default_chain())

# Try 1: Simple string
print("Try 1: String input")
try:
    r = mgr.generate("Say Lumina works in 5 words")
    print(f"SUCCESS: {r.text}")
    print(f"Model: {r.model}")
except Exception as e:
    print(f"Error: {e}")

print()

# Try 2: List of dicts
print("Try 2: List of dicts")
try:
    r = mgr.generate([{"role": "user", "content": "Say hello"}])
    print(f"SUCCESS: {r.text}")
except Exception as e:
    print(f"Error: {e}")

print()

# Try 3: Kwarg
print("Try 3: prompt kwarg")
try:
    r = mgr.generate(prompt="Say hello in 3 words")
    print(f"SUCCESS: {r.text}")
except Exception as e:
    print(f"Error: {e}")

