import json
from typing import Any, Dict, Optional



def parse_nlp_text_to_content_json(nlp_text: str, session_id: Optional[str] = None) -> Dict[str, Any]:
    """Parse structured JSON produced by the LLM.

    This function is intentionally small and robust.
    """

    if nlp_text is None:
        nlp_text = ""

    normalized = nlp_text.strip()

    try:
        data = json.loads(normalized)  # may raise
    except json.JSONDecodeError:
        # LLM returned markdown/plain text; keep PDF stable with placeholders.
        return {
            "CHILD_NAME": "N/A",
            "CHILD_AGE": "N/A",
            "Summary": "-",
            "S": "-",
            "O": "-",
            "A": "-",
            "P": "-",
            "Focus Percent": "0.0",
            "MLU (Mean Length of Utterance)": "-",
            "Vocabulary (TTR/Words)": "-",
            "Syntax": "-",
            "Conversational Skills": "-",
            "Emotion Summary": "No emotion data available.",
            "Semantic Pairs": "-",
        }

    if not isinstance(data, dict):
        raise ValueError("LLM JSON must be an object")


    # If the LLM wraps its payload in {"data": {...}}, unwrap once.
    if "data" in data and isinstance(data["data"], dict) and not any(k in data for k in ["summary", "analysis_results"]):
        data = data["data"]


    analysis = data.get("analysis_results") or {}

    content: Dict[str, Any] = {
        "CHILD_NAME": data.get("child_name", "N/A"),
        "CHILD_AGE": str(data.get("child_age", "N/A")),
        "Summary": data.get("summary", "-"),
        "S": data.get("subjective", "-"),
        "O": data.get("objective", "-"),
        "A": data.get("assessment", "-"),
        "P": data.get("plan", "-"),
        "Focus Percent": analysis.get("focus_percent", data.get("focus_percent", "0.0")),
        "MLU (Mean Length of Utterance)": analysis.get(
            "mlu",
            analysis.get("MLU (Mean Length of Utterance)", "-"),
        ),
        "Vocabulary (TTR/Words)": analysis.get("vocabulary", "-"),
        "Syntax": analysis.get("syntax", "-"),
        "Conversational Skills": analysis.get("conversational_skills", "-"),
        "Emotion Summary": analysis.get("emotion_summary", "-"),
        "Semantic Pairs": analysis.get("semantic_pairs", "-"),
    }

    # Emotion pie chart payload is optional
    if data.get("emotion_data"):
        content["emotion_data"] = data["emotion_data"]

    # Overrides (keep your existing measured focus/MLU/emotion profile if session_id is available)
    if session_id:
        # IMPORTANT: Do NOT import Streamlit page modules here.
        # This parser is used outside the UI page context, and importing
        # `report_note_approval.py` would execute UI code and can trigger
        # StreamlitDuplicateElementKey / circular import issues.
        from nlp.nlp import get_focus_summary, get_emotion_profile
        from database.nlp import get_nlp_result

        actual_focus_pct = get_focus_summary(session_id)
        content["Focus Percent"] = f"{actual_focus_pct:.2f}"

        nlp_data = get_nlp_result(session_id)
        if nlp_data and "mlu" in nlp_data:
            content["MLU (Mean Length of Utterance)"] = f"{nlp_data.get('mlu', 0.0):.2f}"

        emotion_profile = get_emotion_profile(session_id)
        if emotion_profile and emotion_profile.get("dominant") != "Unknown":
            content["emotion_data"] = emotion_profile


    return content

