"""
Personality Engine
Handles profile construction through interviews and chat log analysis.
Generates voice guides that instruct the LLM to match the user's speech patterns.
"""

import json
import logging
import re
from collections import Counter

logger = logging.getLogger("phantom-ai")


# --- Interview Question Bank ---

INTERVIEW_QUESTIONS = [
    {
        "id": "greeting",
        "category": "basics",
        "question": "How do you usually greet people in text? Like if a friend messages you, what's your go-to opener?",
        "examples": "e.g., 'hey', 'yo', 'what's up', 'heyy', 'sup'",
        "analyzes": "greeting_style",
    },
    {
        "id": "agreement",
        "category": "basics",
        "question": "When someone says something you agree with, how do you typically respond?",
        "examples": "e.g., 'bet', 'for sure', 'yeah that works', 'facts', 'true'",
        "analyzes": "agreement_style",
    },
    {
        "id": "disagreement",
        "category": "basics",
        "question": "How do you push back when you disagree with someone? Are you blunt, diplomatic, sarcastic?",
        "examples": "e.g., 'nah that's not it', 'I see your point but...', 'bro what'",
        "analyzes": "disagreement_style",
    },
    {
        "id": "humor",
        "category": "personality",
        "question": "How would you describe your humor? Give me an example of something you'd say that's funny to you.",
        "examples": "e.g., dry/sarcastic, self-deprecating, meme references, roasting friends",
        "analyzes": "humor_style",
    },
    {
        "id": "excitement",
        "category": "emotion",
        "question": "When you're hyped about something, how does that come across in text?",
        "examples": "e.g., 'LETS GOOO', 'yooo no way', 'that's fire', caps lock, exclamation marks",
        "analyzes": "excitement_expression",
    },
    {
        "id": "filler_words",
        "category": "speech",
        "question": "What filler words or phrases do you catch yourself using a lot?",
        "examples": "e.g., 'like', 'honestly', 'ngl', 'lowkey', 'basically', 'tbh', 'imo'",
        "analyzes": "filler_patterns",
    },
    {
        "id": "sentence_length",
        "category": "speech",
        "question": "Do you usually send short messages or longer ones? One-word answers or full paragraphs?",
        "examples": "e.g., 'short and quick', 'depends on the topic', 'I tend to ramble'",
        "analyzes": "verbosity",
    },
    {
        "id": "formality",
        "category": "speech",
        "question": "How formal are you in casual conversation? Do you use proper grammar or nah?",
        "examples": "e.g., 'no caps no punctuation ever', 'proper sentences but casual words', 'depends who I'm talking to'",
        "analyzes": "formality_level",
    },
    {
        "id": "slang",
        "category": "vocabulary",
        "question": "What slang or internet lingo do you use regularly? List as many as you can think of.",
        "examples": "e.g., 'bruh', 'goated', 'cooked', 'valid', 'mid', 'sus', 'ngl', 'fr fr'",
        "analyzes": "slang_vocabulary",
    },
    {
        "id": "never_say",
        "category": "vocabulary",
        "question": "Are there words or phrases you'd NEVER say? Things that would sound weird coming from you?",
        "examples": "e.g., 'certainly', 'indeed', 'I appreciate your perspective', 'delightful'",
        "analyzes": "forbidden_words",
    },
    {
        "id": "topics",
        "category": "personality",
        "question": "What topics make you most talkative? What gets you going?",
        "examples": "e.g., 'gaming', 'tech stuff', 'anime', 'cooking', 'gossip'",
        "analyzes": "interest_areas",
    },
    {
        "id": "sign_off",
        "category": "basics",
        "question": "How do you usually end a conversation or say goodbye?",
        "examples": "e.g., 'peace', 'later', 'ight bet', 'aight', 'gn', just stop responding",
        "analyzes": "sign_off_style",
    },
    {
        "id": "emoji",
        "category": "speech",
        "question": "Do you use emojis? If so, which ones? Or do you avoid them entirely?",
        "examples": "e.g., '💀 and 😭 constantly', 'barely any', 'only 👍', 'I use kaomoji instead'",
        "analyzes": "emoji_usage",
    },
    {
        "id": "sample_casual",
        "category": "samples",
        "question": "Pretend your friend just told you they got a new job. How would you actually respond?",
        "examples": "Type exactly what you'd say — don't clean it up",
        "analyzes": "sample_response_casual",
    },
    {
        "id": "sample_technical",
        "category": "samples",
        "question": "Pretend someone asked you to explain something you know well (coding, a game, anything). Give me a quick explanation like you would to a friend.",
        "examples": "Type naturally — this helps me learn your explaining style",
        "analyzes": "sample_response_technical",
    },
    {
        "id": "sample_disagreement",
        "category": "samples",
        "question": "Pretend someone just said something you think is completely wrong. How do you respond?",
        "examples": "Don't hold back — be real",
        "analyzes": "sample_response_conflict",
    },
]


class PersonalityEngine:
    """Constructs and manages personality profiles."""

    def __init__(self):
        self.current_interview: dict | None = None

    def get_interview_questions(self) -> list[dict]:
        """Return all interview questions for the frontend."""
        return [
            {
                "id": q["id"],
                "category": q["category"],
                "question": q["question"],
                "examples": q["examples"],
            }
            for q in INTERVIEW_QUESTIONS
        ]

    def analyze_interview(self, answers: dict[str, str]) -> dict:
        """
        Analyze interview answers and build a raw personality profile.

        Args:
            answers: dict mapping question ID to the user's answer text

        Returns:
            Raw profile data with extracted patterns
        """
        profile = {
            "greeting_style": "",
            "agreement_style": "",
            "disagreement_style": "",
            "humor_style": "",
            "excitement_expression": "",
            "filler_patterns": [],
            "verbosity": "medium",
            "formality_level": "casual",
            "slang_vocabulary": [],
            "forbidden_words": [],
            "interest_areas": [],
            "sign_off_style": "",
            "emoji_usage": "minimal",
            "sample_responses": {},
            "extracted_phrases": [],
            "avg_sentence_length": 0,
            "punctuation_style": "minimal",
        }

        all_text = ""

        for q in INTERVIEW_QUESTIONS:
            answer = answers.get(q["id"], "").strip()
            if not answer:
                continue

            all_text += " " + answer
            field = q["analyzes"]

            if field.startswith("sample_response"):
                profile["sample_responses"][field] = answer
            elif field == "filler_patterns":
                profile["filler_patterns"] = self._extract_list(answer)
            elif field == "slang_vocabulary":
                profile["slang_vocabulary"] = self._extract_list(answer)
            elif field == "forbidden_words":
                profile["forbidden_words"] = self._extract_list(answer)
            elif field == "interest_areas":
                profile["interest_areas"] = self._extract_list(answer)
            else:
                profile[field] = answer

        # Analyze writing style from all answers combined
        if all_text.strip():
            sentences = [s.strip() for s in re.split(r'[.!?]+', all_text) if s.strip()]
            if sentences:
                lengths = [len(s.split()) for s in sentences]
                profile["avg_sentence_length"] = round(sum(lengths) / len(lengths), 1)

            # Determine verbosity from answer lengths
            avg_answer_len = sum(len(a) for a in answers.values()) / max(len(answers), 1)
            if avg_answer_len < 20:
                profile["verbosity"] = "very_short"
            elif avg_answer_len < 50:
                profile["verbosity"] = "short"
            elif avg_answer_len < 100:
                profile["verbosity"] = "medium"
            else:
                profile["verbosity"] = "verbose"

            # Detect punctuation habits
            has_periods = all_text.count('.') > 3
            has_caps = any(c.isupper() for c in all_text[:50])
            if not has_periods and not has_caps:
                profile["punctuation_style"] = "none"
            elif has_periods and has_caps:
                profile["punctuation_style"] = "standard"
            else:
                profile["punctuation_style"] = "minimal"

            # Extract commonly used phrases (2-grams)
            words = all_text.lower().split()
            bigrams = [f"{words[i]} {words[i+1]}" for i in range(len(words) - 1)]
            common = Counter(bigrams).most_common(10)
            profile["extracted_phrases"] = [bg for bg, count in common if count > 1]

        return profile

    def generate_voice_guide(self, profile_name: str, raw_profile: dict) -> str:
        """
        Generate a natural-language voice guide from a raw profile.
        This gets injected into LLM prompts to match the user's voice.
        """
        guide_parts = [f"## Voice Guide: {profile_name}"]

        # Tone and formality
        formality = raw_profile.get("formality_level", "casual")
        guide_parts.append(f"- Formality: {formality}")

        # Verbosity
        verbosity = raw_profile.get("verbosity", "medium")
        verbosity_map = {
            "very_short": "Extremely brief — one-word to short phrase answers. Never writes paragraphs.",
            "short": "Short and direct. 1-2 sentences max in casual conversation.",
            "medium": "Medium length. A few sentences when engaged, shorter when not.",
            "verbose": "Tends to write longer messages. Detailed explanations and stories.",
        }
        guide_parts.append(f"- Message length: {verbosity_map.get(verbosity, verbosity)}")

        # Greetings
        if raw_profile.get("greeting_style"):
            guide_parts.append(f"- Greetings: {raw_profile['greeting_style']}")

        # Agreement
        if raw_profile.get("agreement_style"):
            guide_parts.append(f"- Agreement: {raw_profile['agreement_style']}")

        # Disagreement
        if raw_profile.get("disagreement_style"):
            guide_parts.append(f"- Disagreement: {raw_profile['disagreement_style']}")

        # Humor
        if raw_profile.get("humor_style"):
            guide_parts.append(f"- Humor: {raw_profile['humor_style']}")

        # Excitement
        if raw_profile.get("excitement_expression"):
            guide_parts.append(f"- Excitement: {raw_profile['excitement_expression']}")

        # Fillers
        if raw_profile.get("filler_patterns"):
            fillers = ", ".join(raw_profile["filler_patterns"])
            guide_parts.append(f"- Common filler words/phrases: {fillers}")

        # Slang
        if raw_profile.get("slang_vocabulary"):
            slang = ", ".join(raw_profile["slang_vocabulary"])
            guide_parts.append(f"- Slang/lingo used: {slang}")

        # Forbidden words
        if raw_profile.get("forbidden_words"):
            forbidden = ", ".join(raw_profile["forbidden_words"])
            guide_parts.append(f"- NEVER use these words/phrases: {forbidden}")

        # Sign off
        if raw_profile.get("sign_off_style"):
            guide_parts.append(f"- Sign off: {raw_profile['sign_off_style']}")

        # Emoji
        if raw_profile.get("emoji_usage"):
            guide_parts.append(f"- Emoji usage: {raw_profile['emoji_usage']}")

        # Punctuation
        punct = raw_profile.get("punctuation_style", "minimal")
        punct_map = {
            "none": "No periods, no capitalization. Everything lowercase, no punctuation.",
            "minimal": "Occasional punctuation. Not strict about grammar.",
            "standard": "Uses proper punctuation and capitalization.",
        }
        guide_parts.append(f"- Punctuation: {punct_map.get(punct, punct)}")

        # Sample phrases
        if raw_profile.get("sample_responses"):
            guide_parts.append("- Example responses (match this style):")
            for key, sample in raw_profile["sample_responses"].items():
                label = key.replace("sample_response_", "").replace("_", " ")
                guide_parts.append(f'  [{label}]: "{sample}"')

        # Topics
        if raw_profile.get("interest_areas"):
            topics = ", ".join(raw_profile["interest_areas"])
            guide_parts.append(f"- Gets talkative about: {topics}")

        return "\n".join(guide_parts)

    def _extract_list(self, text: str) -> list[str]:
        """Extract a list of items from freeform text."""
        # Try comma-separated first
        if "," in text:
            items = [item.strip().strip("'\"") for item in text.split(",")]
        # Try space-separated with quotes
        elif "'" in text or '"' in text:
            items = re.findall(r"['\"]([^'\"]+)['\"]", text)
        else:
            # Split on common delimiters
            items = re.split(r'[,;/\n]+', text)

        return [item.strip() for item in items if item.strip() and len(item.strip()) < 50]
