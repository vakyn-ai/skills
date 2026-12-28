"""Staff ask questions about the 30-page expense policy; the model answers from the policy."""

from .llm import ask

POLICY_PATH = "docs/expense-policy.txt"  # about 22,000 tokens


def answer(question: str) -> str:
    policy = open(POLICY_PATH).read()
    system = "Answer the staff member's question from the expense policy only. Quote the section."
    return ask("gpt-4.1", system, f"POLICY:\n{policy}\n\nQUESTION: {question}", temperature=0.2)
