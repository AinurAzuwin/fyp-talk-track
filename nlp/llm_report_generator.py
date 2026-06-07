from openai import OpenAI
from config.settings import OPENAI_API_KEY
from typing import Dict, Any, Optional

# Initialize OpenAI client
client = OpenAI(api_key=OPENAI_API_KEY)


def generate_report_text(
    nlp_data: Dict[str, Any],
    previous_nlp_data: Optional[Dict[str, Any]] = None,
) -> str:
    """Generate a report text using OpenAI API based on NLP data.

    Returns the model output as plain text.
    """

    previous_info = ""
    if previous_nlp_data:
        previous_info = f"""
Previous Session Data for Comparison:
- Focus Percent: {previous_nlp_data.get('focus_percent', 0.0)}
- Emotion Summary: {previous_nlp_data.get('emotion_summary', {})}
- Vocabulary: {previous_nlp_data.get('vocabulary', {})}
- Syntax: {previous_nlp_data.get('syntax', {})}
- MLU: {previous_nlp_data.get('mlu', 0.0)}
- Conversational Skills: {previous_nlp_data.get('conversational', {})}
- Semantic Pairs: {previous_nlp_data.get('semantic_pairs', [])}
- Diagnosis: {previous_nlp_data.get('diagnosis', [])}

Include a comparison in the Summary section, noting improvements or areas needing attention compared to the previous session.
"""

    # Keep f-string expressions shallow: build variable first, then interpolate.
    comparison_sentence = (
        "If previous data is provided, compare to the last session, highlighting progress or concerns."
        if previous_nlp_data
        else "This is the first session, so no comparison is available."
    )

    # Prepare data for sections (avoid complex inline expressions inside f-strings)
    semantic_pairs_data = nlp_data.get('semantic_pairs', [])
    emotion_summary_data = nlp_data.get('emotion_summary', {})
    vocabulary_data = nlp_data.get('vocabulary', {})
    syntax_data = nlp_data.get('syntax', {})
    conversational_data = nlp_data.get('conversational', {})
    metrics_normalized = nlp_data.get('metrics_normalized', {})
    language_composite_score = nlp_data.get('language_composite_score', None)
    language_risk_label = nlp_data.get('language_risk_label', None)

    # NOTE: Use one format() template to prevent Python from hitting
    # f-string parsing limits.
    prompt_template = r"""
You are a licensed language therapist preparing an AI-assisted clinical screening report for parents.
The purpose of this report is to SUPPORT understanding of the child's language and attention development.
This is a SCREENING report, NOT a medical diagnosis.

Write in a clear, supportive, parent-friendly tone.
Avoid medical jargon or explain it simply.
Do NOT use the word "diagnosis".
Use terms such as "potential indicators", "risk level", or "patterns consistent with".

Return ONLY STRICT JSON (no markdown, no surrounding backticks).
The JSON schema must be exactly:
{
  "child_name": string,
  "child_age": string,
  "summary": string,
  "subjective": string,
  "objective": string,
  "assessment": string,
  "plan": string,
  "analysis_results": {
    "focus_percent": number,
    "emotion_summary": string,
    "vocabulary": string,
    "syntax": string,
    "mlu": number,
    "conversational_skills": string,
    "semantic_pairs": string
  },
  "language_delay": {
    "composite_score": number,
    "risk_label": string
  },
  "emotion_data": {"dominant": string, "consistency": number, "counts": {"happy": number, "sad": number, "neutral": number, "angry": number}}
}

IMPORTANT:
- Put all values with correct types.
- Do not include comments.

NLP Data for Reference:
- Focus Percent: {focus_percent}
- Emotion Summary: {emotion_summary_data}
- Vocabulary: {vocabulary_data}
- Syntax: {syntax_data}
- MLU: {mlu}
- Conversational Skills: {conversational_data}
- Semantic Pairs: {semantic_pairs_data}

Language Delay Risk (8-metric model):
- Composite Score: {language_composite_score}
- Risk Label: {language_risk_label}
- Normalized Metric Scores (0..1, higher is better): {metrics_normalized}

Therapy Session Report (SOAP Format)

Child Name: {child_name}

Age: {child_age}

Summary:
[Write a brief, parent-friendly summary of the child's performance in this session based on the provided NLP data. {comparison_sentence}]

S – Subjective:
[Summarize therapist observations, or child’s expressed difficulties in simple language in a paragraph based on the session data.]

O – Objective:
[Base this section strictly on the observed and measured session data from the NLP Data for Reference in a paragraph. Summarize the key metrics and findings.]

Analysis Results:

1. Focus Percent: {focus_percent}

2. Emotion Summary:
[Summarize the child's emotional expressions during the session in simple terms based on {emotion_summary_data}.]

3. Vocabulary:
[Describe the child's word usage and any notable vocabulary development based on {vocabulary_data}.]

4. Syntax:
[Explain the child's sentence structure and grammar in an accessible way based on {syntax_data}.]

5. MLU (Mean Length of Utterance): {mlu}

6. Conversational Skills:
[Assess how well the child engaged in conversation, turn-taking, etc. based on {conversational_data}.]

7. Semantic Pairs:
[Describe the child's semantic understanding and word associations based on {semantic_pairs_data}.]

8. Language Delay Risk (Screening Model):
- Composite Score: {language_composite_score}
- Risk Label: {language_risk_label}

IMPORTANT: The 'O – Objective' section must be a summary paragraph. Do not put the detailed list in 'O – Objective'. The detailed list belongs under 'Analysis Results:' with the numbered items.

A – Assessment (Screening Interpretation):
[Provide a professional screening interpretation focused on language delay risk.

Use this mapping from the computed Risk Label:
- LANGUAGE_DELAY_HIGH_RISK -> "Potential risk of language delay"
- LANGUAGE_DELAY_LOW_RISK -> "Some areas of concern; monitoring and further assessment recommended"
- NORMAL -> "Language development within the expected range for the child's age"

IMPORTANT RULES:
- Do NOT state a medical diagnosis
- Clearly mention that this is a preliminary screening interpretation
- Use cautious and ethical wording
- Reference the 8-metric model briefly, especially the lowest-scoring metrics]

P – Plan:
[Outline next steps for therapy support based on the assessment, including:
- Focus areas for upcoming sessions
- Home-based support suggestions
- Monitoring or follow-up plans
Do NOT include medical treatment or medication advice.]

{previous_info}
""".strip()

    prompt = prompt_template.replace("{", "{{").replace("}", "}}")
    prompt = prompt.replace("{{focus_percent}}", "{focus_percent}")
    prompt = prompt.replace("{{emotion_summary_data}}", "{emotion_summary_data}")
    prompt = prompt.replace("{{vocabulary_data}}", "{vocabulary_data}")
    prompt = prompt.replace("{{syntax_data}}", "{syntax_data}")
    prompt = prompt.replace("{{conversational_data}}", "{conversational_data}")
    prompt = prompt.replace("{{semantic_pairs_data}}", "{semantic_pairs_data}")
    prompt = prompt.replace("{{mlu}}", "{mlu}")
    prompt = prompt.replace("{{metrics_normalized}}", "{metrics_normalized}")
    prompt = prompt.replace("{{language_composite_score}}", "{language_composite_score}")
    prompt = prompt.replace("{{language_risk_label}}", "{language_risk_label}")
    prompt = prompt.replace("{{child_name}}", "{child_name}")
    prompt = prompt.replace("{{child_age}}", "{child_age}")
    prompt = prompt.replace("{{comparison_sentence}}", "{comparison_sentence}")
    prompt = prompt.replace("{{previous_info}}", "{previous_info}")

    prompt = prompt.format(

        focus_percent=nlp_data.get('focus_percent', 0.0),
        emotion_summary_data=emotion_summary_data,
        vocabulary_data=vocabulary_data,
        syntax_data=syntax_data,
        conversational_data=conversational_data,
        semantic_pairs_data=semantic_pairs_data,
        mlu=nlp_data.get('mlu', 0.0),
        metrics_normalized=metrics_normalized,
        language_composite_score=language_composite_score,
        language_risk_label=language_risk_label,
        child_name=nlp_data.get('child_name', 'Unknown'),
        child_age=nlp_data.get('child_age', 'Unknown'),
        comparison_sentence=comparison_sentence,
        previous_info=previous_info,
    )

    try:
        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {
                    "role": "system",
                    "content": "You are a professional speech therapist generating reports based on NLP analysis.",
                },
                {"role": "user", "content": prompt},
            ],
            max_tokens=1000,
            temperature=0.7,
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        return f"Error generating report: {str(e)}"

