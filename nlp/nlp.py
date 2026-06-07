# nlp/full_analysis.py
import string
from collections import Counter
import spacy
from sentence_transformers import SentenceTransformer, util
import boto3
from boto3.dynamodb.conditions import Key
from typing import List, Dict, Any

from nlp.language_risk import clamp01, normalize_ratio, language_risk_label_from_score, compute_eye_emotion_metric_score

# -------- CONFIG (no hardcoded AWS keys) ----------
dynamodb = boto3.resource("dynamodb", region_name="ap-southeast-5")

table_msgs = dynamodb.Table("messages")
table_sess = dynamodb.Table("sessions")
table_focus = dynamodb.Table("FocusSummaries")
# FocusSummaries is expected to store a single aggregated percent_focused per completed session.
# Some deployments also store multiple records; we handle both in get_focus_summary().

table_emot = dynamodb.Table("Emotion")

# -------- MODELS (load once) ----------
try:
    nlp = spacy.load("en_core_web_sm")
except Exception as e:
    raise RuntimeError("spaCy model 'en_core_web_sm' not found. Run: python -m spacy download en_core_web_sm") from e

try:
    semantic_model = SentenceTransformer('paraphrase-multilingual-MiniLM-L12-v2')
except Exception as e:
    raise RuntimeError("sentence-transformers model load error. Install 'sentence-transformers'") from e

# -------- HELPERS: DB retrieval ----------
def get_messages_ordered(session_id: str) -> List[Dict[str, Any]]:
    """Fetch and normalize conversation messages for a session.

    Normalizes fields to:
      - role: assistant/user/...
      - content: message text
      - Timestamp/timestamp: ISO string (if present)

    Supports multiple Dynamo schemas:
      1) PK: session_id, SK: Timestamp (used by pages/therapist/database_handler.py)
      2) Legacy/alternate: PK key name or different timestamp attribute name

    If the table/resource is missing, returns [].
    """

    def _normalize_item(it: Dict[str, Any]) -> Dict[str, Any]:
        role = it.get('role') or it.get('Role') or it.get('sender') or it.get('Sender')
        # Normalize common role naming
        if isinstance(role, str):
            role_norm = role.lower()
        else:
            role_norm = ''

        content = it.get('content') or it.get('Content') or it.get('text') or it.get('Text') or it.get('message') or it.get('Message')

        ts = it.get('Timestamp') or it.get('timestamp') or it.get('time') or it.get('Time') or ''
        return {
            'role': role_norm,
            'content': content if content is not None else '',
            'Timestamp': ts,
            'timestamp': ts,
        }

    try:
        # Primary attempt: query by partition key `session_id`.
        resp = table_msgs.query(
            KeyConditionExpression=Key('session_id').eq(session_id),
            ScanIndexForward=True
        )
        items = resp.get('Items', [])

    except Exception as e:
        msg = str(e)
        if 'ResourceNotFoundException' in msg or 'Requested resource not found' in msg:
            print(f"⚠️ messages table not found; returning empty messages: {e}")
            return []

        # Fallback attempt: scan by session_id attribute name.
        try:
            resp = table_msgs.scan()
            items = resp.get('Items', [])
            filtered = []
            for it in items:
                sid_val = it.get('session_id') or it.get('SessionID') or it.get('SessionId') or it.get('sessionId')
                if str(sid_val) == str(session_id):
                    filtered.append(it)
            items = filtered
        except Exception as scan_e:
            raise RuntimeError(f"Error querying messages table: {e}; fallback scan failed: {scan_e}") from e


    # Normalize and sort by available timestamp
    normalized = [_normalize_item(it) for it in items]

    def _ts_key(m):
        t = m.get('Timestamp') or m.get('timestamp')
        return t if isinstance(t, str) else str(t or '')

    normalized.sort(key=_ts_key)

    # Drop empty content messages
    return [m for m in normalized if (m.get('content') or '').strip()]


def get_session_metadata(session_id: str):
    """Return child_name and child_age from sessions table (fallbacks if missing)."""
    try:
        resp = table_sess.get_item(Key={'session_id': session_id})
        item = resp.get('Item') or {}
    except Exception:
        item = {}
    # field names per your schema
    child_name = item.get("child_name") or item.get("childId") or "Unknown"
    # metadata may be nested
    metadata = item.get("child_metadata") or item.get("metadata") or {}
    # Dynamo returns numbers as strings sometimes; handle that
    age = None
    try:
        # metadata may have nested structure like {"child_age": {"N": "6"}} or direct number
        ca = metadata.get("child_age") if isinstance(metadata, dict) else None
        if isinstance(ca, dict) and "N" in ca:
            age = int(ca["N"])
        elif isinstance(ca, (int, float, str)):
            age = int(ca)
        else:
            age = int(item.get("child_age") or item.get("age") or 6)
    except Exception:
        age = 6
    return child_name, age

def get_focus_summary(session_id: str) -> float:
    """Return focus percent normalized 0..1. If not found, return 0.0"""
    try:
        # FocusSummaries uses PK=session_id (String) in Dynamo.
        # Some environments store different logical IDs (e.g., UUID) in FocusSummaries.
        # We try:
        #  1) exact match
        #  2) match by stripping known prefixes like "session_"
        #  3) match by UUID-like IDs stored in FocusSummaries (scan fallback; limited)
        resp = table_focus.get_item(Key={'session_id': session_id})
        itm = resp.get("Item")

        if not itm:
            # try normalized id variants
            candidates = []
            if isinstance(session_id, str):
                candidates.append(session_id.replace('session_', ''))
                candidates.append(session_id.replace('SESSION_', ''))
                candidates.append(session_id)
            else:
                candidates.append(session_id)

            for cand in candidates:
                if cand == session_id:
                    continue
                try:
                    r2 = table_focus.get_item(Key={'session_id': cand})
                    itm = r2.get('Item')
                    if itm:
                        break
                except Exception:
                    continue

        if not itm:
            # Debug breadcrumbs
            try:
                print(f"[NLP DEBUG][focus] No FocusSummaries item for session_id={session_id}")
            except Exception:
                pass
            return 0.0


        try:
            print(f"[NLP DEBUG][focus] keys={list(itm.keys())}")
            print(f"[NLP DEBUG][focus] percent_focused raw={itm.get('percent_focused')}")
            print(f"[NLP DEBUG][focus] percentFocus raw={itm.get('percentFocus')}")
        except Exception:
            pass

        # tolerate different field names
        # NOTE: your field is expected to be `percent_focused`.
        pct = (

            itm.get("percent_focused")
            or itm.get("percentFocus")
            or itm.get("average_focus")
            or itm.get("focus")
            or itm.get("percent")
            or itm.get("percentFocused")
        )

        if pct is None:
            return 0.0
        # If value is like '42.5' or 42.5 interpret accordingly
        try:
            pct = float(pct)
        except Exception:
            # maybe stored as dict {'N': '42.5'}
            if isinstance(pct, dict) and "N" in pct:
                pct = float(pct["N"])
            else:
                pct = 0.0
        # accept either 0..1 or 0..100
        if 0 <= pct <= 1:
            return round(pct, 2)
        else:
            return round(min(max(pct / 100.0, 0.0), 1.0), 2)
    except Exception:
        return 0.0

def get_emotion_profile(session_id: str):
    """
    Query Emotion table and return dominant emotion, consistency (0..1),
    and counts dict + avg confidence if available.
    """
    try:
        resp = table_emot.query(KeyConditionExpression=Key('session_id').eq(session_id), ScanIndexForward=True)
        items = resp.get("Items", [])
    except Exception:
        items = []
    if not items:
        return {"dominant": "Unknown", "consistency": 0.0, "counts": {}, "avg_confidence": 0.0}

    # try common field names for label & confidence
    labels = []
    confs = []
    for it in items:
        label = it.get("predicted_emotion") or it.get("emotion") or it.get("label") or None
        if label:
            labels.append(label)
        c = it.get("confidence") or it.get("score") or it.get("conf") or None
        if c is not None:
            try:
                confs.append(float(c))
            except Exception:
                if isinstance(c, dict) and "N" in c:
                    confs.append(float(c["N"]))
    if not labels:
        return {"dominant": "Unknown", "consistency": 0.0, "counts": {}, "avg_confidence": round(sum(confs)/len(confs),2) if confs else 0.0}
    counts = Counter(labels)
    dominant, cnt = counts.most_common(1)[0]
    consistency = round(cnt / len(labels), 2)
    avg_conf = round(sum(confs)/len(confs), 2) if confs else 0.0
    return {"dominant": dominant, "consistency": consistency, "counts": dict(counts), "avg_confidence": avg_conf}

# -------- NLP metric helpers ----------
def clean_and_tokenize_simple(text: str) -> List[str]:
    text = (text or "").lower()
    text = text.translate(str.maketrans("", "", string.punctuation))
    text = text.replace("\n", " ")
    tokens = [t for t in text.split() if t]
    return tokens

def calculate_ttr_from_tokens(tokens: List[str]):
    if not tokens:
        return 0.0, 0, 0
    total = len(tokens)
    unique = len(set(tokens))
    return round(unique / total, 2), total, unique

def syntactic_metrics_text(text: str):
    doc = nlp(text or "")
    sents = list(doc.sents)
    num_sent = len(sents)
    if num_sent > 0:
        avg_len = round(sum(len(s) for s in sents) / num_sent, 2)
    else:
        avg_len = 0.0
    complete = sum(1 for s in sents if any(tok.dep_ == "nsubj" for tok in s))
    incomplete = num_sent - complete
    return {"num_sentences": num_sent, "avg_sentence_len_words": avg_len, "complete_sentences": complete, "incomplete_sentences": incomplete}

def semantic_similarity_pair(a: str, b: str) -> float:
    """Return cosine similarity between two short texts (0..1)."""
    if not a or not b:
        return 0.0
    try:
        emb_a = semantic_model.encode(a, convert_to_tensor=True)
        emb_b = semantic_model.encode(b, convert_to_tensor=True)
        sim = util.cos_sim(emb_a, emb_b).item()
        # clamp and round
        return round(float(max(min(sim, 1.0), -1.0)), 4)
    except Exception:
        return 0.0

# -------- Main merged runner ----------
def run_full_analysis(session_id: str) -> Dict[str, Any]:
    """Run the NLP + behavioral screening analysis.

    Produces an 8-metric language-delay risk model:
      - metrics_normalized: 8 normalized metric scores (0..1, higher is better)
      - language_composite_score: average of 8 metric scores
      - language_risk_label:
          <0.4  -> LANGUAGE_DELAY_HIGH_RISK
          <0.7  -> LANGUAGE_DELAY_LOW_RISK
          >=0.7 -> NORMAL

    Returns a dictionary including legacy fields for backward compatibility.
    """

    # 1) session metadata
    child_name, child_age = get_session_metadata(session_id)
    focus_pct = get_focus_summary(session_id)

    # 2) messages (ordered)
    items = get_messages_ordered(session_id)
    # DEBUG: verify we can actually read messages
    try:
        print("[NLP DEBUG] session_id:", session_id)
        print("[NLP DEBUG] messages_count:", len(items))
        if items:
            print("[NLP DEBUG] first_item_keys:", list(items[0].keys()))
            print("[NLP DEBUG] first_item_sample:", {k: items[0].get(k) for k in ('role','content','Timestamp','timestamp') if k in items[0]})
    except Exception:
        pass


    # build ordered lists and per-turn pairing (assistant -> next child)
    kid_msgs = []
    assistant_msgs = []
    # for pairing
    pairs = []
    last_assistant = None

    for it in items:
        role = (it.get("role") or "").lower()
        content = it.get("content") or it.get("text") or ""
        if not content:
            continue
        if role in ("assistant", "ai"):
            assistant_msgs.append(content)
            last_assistant = content
        elif role in ("user", "child"):
            kid_msgs.append(content)
            # pair with previous assistant message (one-to-one match)
            if last_assistant:
                sim = semantic_similarity_pair(last_assistant, content)
                pairs.append({"assistant": last_assistant, "child": content, "similarity": sim})
                last_assistant = None
        else:
            # ignore other roles
            continue

    child_turns = len(kid_msgs)
    assistant_turns = len(assistant_msgs)

    # 3) vocabulary (TTR) computed across all child utterances combined
    all_child_text = " ".join(kid_msgs)
    tokens = clean_and_tokenize_simple(all_child_text)
    ttr_score, total_words, unique_words = calculate_ttr_from_tokens(tokens)

    # 4) syntactic metrics on combined child text
    syntax = syntactic_metrics_text(all_child_text)

    # 5) MLU (Mean Length of Utterance) - average tokens per child message
    mlu = round((total_words / child_turns), 2) if child_turns > 0 else 0.0

    # 6) conversational metrics
    total_turns = child_turns + assistant_turns
    turn_ratio = round(child_turns / total_turns, 2) if total_turns > 0 else 0.0

    # 7) semantic pair summary
    avg_pair_sim = round(sum(p["similarity"] for p in pairs) / len(pairs), 2) if pairs else 0.0

    # 8) emotion summary
    emotion_summary = get_emotion_profile(session_id)

    # 9) DIAGNOSIS (ONLY: Normal, ADHD, Language Delay)
    diagnosis_reasons = []

    # -------- 8-metric language delay risk model --------
    # Expected MLU by age (provided by you)
    if child_age <= 3:
        expected_mlu = 3.0
    elif 4 <= child_age <= 6:
        expected_mlu = 4.0
    else:
        expected_mlu = 5.0

    low_mlu = mlu < expected_mlu
    low_focus = focus_pct < 0.5
    high_arousal = emotion_summary["dominant"] in ["Excited", "Stressed", "Angry"]


    # 1) MLU
    metric_mlu = clamp01((mlu / expected_mlu) if expected_mlu > 0 else 0.0)

    # 2) Lexical Diversity (TTR)
    # Spec: indicator of risk if ttr_score / 0.4
    metric_lexical_diversity = clamp01((ttr_score / 0.4) if 0.4 > 0 else 0.0)

    # 3) Repetitive vocabulary usage
    # Approx: lower diversity => higher repetition; invert TTR-based diversity.
    # If there is no lexical evidence (ttr_score==0 typically happens when tokens are empty),
    # treat repetition metric as 0 to avoid inflating composite scores.
    metric_repetitive_vocab = 0.0 if ttr_score <= 0.0 else clamp01(1.0 - metric_lexical_diversity)


    # 4) Syntactic Completeness
    total_sentences = syntax.get("num_sentences", 0) or 0
    complete_sentences = syntax.get("complete_sentences", 0) or 0
    metric_syntactic_completeness = clamp01(complete_sentences / total_sentences) if total_sentences > 0 else 0.0

    # 5) Syntactic Length
    # Spec: avg_sentence_length / expected_MLU
    avg_sentence_len = syntax.get("avg_sentence_len_words", 0.0) or 0.0
    metric_syntactic_length = clamp01((avg_sentence_len / expected_mlu) if expected_mlu > 0 else 0.0)

    # 6) Conversational Participation
    # Spec: (turn_ratio / 0.3 + turns / 5) / 2
    turns = (child_turns + assistant_turns)  # engagement proxy
    metric_conversational_participation = clamp01(((turn_ratio / 0.3 if 0.3 > 0 else 0.0) + (turns / 5.0 if 5.0 > 0 else 0.0)) / 2.0)

    # 7) Semantic Coherence
    # Spec: avg_cosine_similarity / 0.5
    metric_semantic_coherence = clamp01((avg_pair_sim / 0.5) if 0.5 > 0 else 0.0)

    # 8) Eye Focus + Emotion Stability (combined into one 0..1 metric to keep total metrics = 8)
    emotion_consistency = float(emotion_summary.get("consistency", 0.0) or 0.0)
    dominant = str(emotion_summary.get("dominant", "Unknown") or "Unknown")
    emotion_penalty_applies = dominant in ["Sad", "Angry", "Stressed"]
    metric_eye_emotion = compute_eye_emotion_metric_score(focus_pct, emotion_consistency, emotion_penalty_applies)

    metrics_normalized = {
        "MLU": round(metric_mlu, 3),
        "Lexical Diversity": round(metric_lexical_diversity, 3),
        "Repetitive vocabulary usage": round(metric_repetitive_vocab, 3),
        "Syntactic Completeness": round(metric_syntactic_completeness, 3),
        "Syntactic Length": round(metric_syntactic_length, 3),
        "Conversational Participation": round(metric_conversational_participation, 3),
        "Semantic Coherence": round(metric_semantic_coherence, 3),
        "Eye Focus + Emotion Stability": round(metric_eye_emotion, 3),
    }

    # Composite score is average of all 8 metrics
    metric_values = list(metrics_normalized.values())
    language_composite_score = round(sum(metric_values) / len(metric_values), 3) if metric_values else 0.0
    language_risk_label = language_risk_label_from_score(language_composite_score)

    # Also keep legacy diagnosis logic untouched for any existing UI
    # (Language delay risk is now represented by language_risk_label/score/metrics_normalized)

    # Final assembled result
    # child_id is stored in sessions table; try best-effort retrieval.
    child_id = ""
    try:
        # sessions table fields are accessed in get_session_metadata() but it only returns name/age.
        from database.sessions import get_session_by_id
        sess = get_session_by_id(session_id)
        if sess:
            child_id = str(sess.get('child_id') or sess.get('childId') or '')
    except Exception:
        child_id = ""

    result = {
        "session_id": session_id,
        "child_id": child_id,
        "child_name": child_name,
        "child_age": child_age,

        "focus_percent": focus_pct,
        "emotion_summary": emotion_summary,
        "vocabulary": {
            "ttr": ttr_score,
            "total_words": total_words,
            "unique_words": unique_words
        },
        "syntax": syntax,
        "mlu": mlu,
        "conversational": {
            "child_turns": child_turns,
            "assistant_turns": assistant_turns,
            "turn_ratio_child_over_total": turn_ratio
        },
        "semantic_pairs": pairs,
        "avg_pair_similarity": avg_pair_sim,
        "diagnosis": diagnosis_reasons,

        # New screening outputs
        "metrics_normalized": metrics_normalized,
        "language_composite_score": language_composite_score,
        "language_risk_label": language_risk_label,
    }

    return result


# If run directly, accept session_id as argument for testing
if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        sid = sys.argv[1]
    else:
        sid = "session_35ddb1f00387"  # default for testing
    out = run_full_analysis(sid)
    import json
    print(json.dumps(out, indent=2, ensure_ascii=False))
    # Optionally save to DB
    from database.nlp import save_nlp_result
    try:
        save_nlp_result(sid, out)
        print(f"NLP result saved for session {sid}")
    except Exception as e:
        print(f"Failed to save NLP result: {e}")
