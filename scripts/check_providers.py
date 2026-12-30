"""Run explicitly with python -m scripts.check_providers ollama|groq|gemini.

Only the selected provider receives a fixed synthetic prompt. No user data,
raw responses, provider exceptions or credentials are printed.
"""
import argparse
import sys

from llm.errors import LLMError, RateLimitError
from llm.manager import LLMManager, build_default_chain


class Busy:
    model = "synthetic-primary"

    def complete(self, messages):
        raise RateLimitError("simulated rate limit")


def check(provider):
    clients = [client for client in build_default_chain()
               if type(client).__name__.lower() == provider + "client"]
    if not clients:
        print(provider, "not configured")
        return 2
    failures = 0
    for index, client in enumerate(clients, 1):
        manager = LLMManager([Busy(), client])
        try:
            result = manager.generate("In one short sentence, explain what a database is.")
        except LLMError:
            failures += 1
            print(provider, index, "failed", manager.fallback_log[-1].split(":")[-1][:32])
            continue
        if (result.model != client.model or not result.text.strip()
                or manager.fallback_log != ["synthetic-primary:RateLimitError", client.model + ":ok"]):
            failures += 1
            print(provider, index, "unexpected result")
        else:
            print(provider, index, "live completion after simulated 429 passed")
    return int(bool(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=["ollama", "groq", "gemini"])
    sys.exit(check(parser.parse_args().provider))
