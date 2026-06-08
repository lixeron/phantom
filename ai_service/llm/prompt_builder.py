"""
Prompt construction for LLM suggestion generation.
Builds context-aware prompts from transcript history + personality voice guide.
"""

from typing import Optional

MAX_TRANSCRIPT_TURNS = 20


def build_system_prompt(voice_guide: str) -> str:
    return (
        "You are Phantom, a real-time conversation copilot. Your job is to generate response "
        "suggestions that sound exactly like the user — not like an AI assistant.\n\n"
        "HARD RULES — no exceptions:\n"
        "- Return ONLY a valid JSON array of exactly 3 strings, nothing else\n"
        "- Never use these AI opener phrases: 'Certainly', 'Great question', 'Absolutely', "
        "'I'd be happy to', 'Of course', 'Sure!', 'Indeed', 'Certainly!'\n"
        "- Sound like a real human texting or speaking casually\n"
        "- Match the user's verbosity, punctuation, slang, and tone as described below\n"
        "- Each suggestion should be a meaningfully different angle, not minor rewording\n\n"
        + voice_guide
    )


def build_user_message(
    transcript: list[dict],
    briefing: Optional[str] = None,
    rephrase: bool = False,
) -> str:
    parts: list[str] = []

    if briefing:
        parts.append(f"[CONTEXT / BRIEFING]\n{briefing}\n")

    parts.append("[CONVERSATION TRANSCRIPT]")
    recent = transcript[-MAX_TRANSCRIPT_TURNS:]
    for entry in recent:
        label = "You" if entry["speaker"] == "user" else "Them"
        parts.append(f"{label}: {entry['text']}")

    if not recent:
        parts.append("(no conversation yet — generate opener suggestions)")

    if rephrase:
        parts.append(
            "\n[NOTE: The previous suggestions didn't fit. "
            "Generate 3 fresh alternatives with different wording and angles.]"
        )

    parts.append("\nGenerate 3 response suggestions as a JSON array of strings.")
    return "\n".join(parts)
