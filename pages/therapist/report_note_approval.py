import streamlit as st
from streamlit_option_menu import option_menu
from database.children import get_children_by_therapist
from database.reports import get_reports_by_child, approve_report, create_report, update_report_text
from database.sessions import get_sessions_by_child, get_session_by_id
from database.nlp import get_nlp_result, save_nlp_result, get_previous_nlp_result
from database.users import get_user_by_id
from nlp.llm_report_generator import generate_report_text
from nlp.nlp import run_full_analysis, get_focus_summary, get_emotion_profile
from pages.therapist.parse_report_json import parse_nlp_text_to_content_json



from utils.session_state import clear_cookies
from utils.ui_components import render_footer
import uuid
import re
from reportlab.lib import colors
from io import BytesIO
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.graphics.shapes import Drawing, Rect, String, Line
from reportlab.graphics.charts.piecharts import Pie
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image, Table, TableStyle, PageBreak
from reportlab.lib.units import inch


def strip_markdown(text):
    """Strip basic markdown formatting to display as plain text with bold preserved."""
    text = re.sub(r'\*(.*?)\*', r'\1', text)
    text = re.sub(r'^#+\s*', '', text, flags=re.MULTILINE)
    text = re.sub(r'\[([^\]]+)\]\([^\)]+\)', r'\1', text)
    return text


def format_report_text(text):
    """Convert markdown report to plain text format as specified."""
    text = strip_markdown(text)
    text = re.sub(r'\*\*', '', text)
    text = re.sub(r'A – Assessment \(Screening Interpretation\)', r'A – Assessment', text)
    text = re.sub(r'(S – Subjective)(?!:)', r'\1:', text)
    text = re.sub(r'(O – Objective)(?!:)', r'\1:', text)
    text = re.sub(r'(A – Assessment)(?!:)', r'\1:', text)
    text = re.sub(r'\n\s*\n', '\n', text)
    text = re.sub(r'(\n[A-Z] – [A-Za-z]+.*?:)', r'\n\n\1', text)
    text = re.sub(r'\nAge:', r'\n\nAge:', text)
    text = re.sub(r'\nSummary:', r'\n\nSummary:', text)
    text = re.sub(r'(Analysis Results:)', r'\n\n\1', text)
    text = re.sub(r'(\n\d+\.)', r'\n\1', text)
    text = re.sub(r'\n{3,}', '\n\n', text)

    bold_phrases = [
        r'Therapy Session Report \(SOAP Format\)',
        r'Child Name:',
        r'Age:',
        r'2\. Emotion Summary:',
        r'2\. Emotion:',
        r'Summary:',
        r'S – Subjective:',
        r'O – Objective:',
        r'Analysis Results:',
        r'1\. Focus Percent:',
        r'3\. Vocabulary:',
        r'4\. Syntax:',
        r'5\. MLU \(Mean Length of Utterance\):',
        r'6\. Conversational Skills:',
        r'7\. Semantic Pairs:',
        r'A – Assessment:',
        r'P – Plan:'
    ]
    for phrase in bold_phrases:
        text = re.sub(rf'({phrase})', r'**\1**', text)

    return text.strip()


REPORT_TITLE = "THERAPY SESSION REPORT"
OUTPUT_FILENAME_TEMPLATE = "Therapy_Report_{CHILD_NAME}_{SESSION_DATE}.pdf"


def parse_nlp_text_to_content(nlp_text, session_id=None):
    content = {}

    # NOTE:

    # PDF parsing is regex-based. The most common issue is “field bleeding” between
    # numbered Analysis Results entries when headings differ slightly.
    # The implementation below parses the Analysis Results block first, then
    # extracts each numbered metric from that block.


    # Ensure markdown artifacts do not leak into PDF.
    # Your PDF uses ReportLab Paragraph (supports limited markup), so strip only the
    # specific markdown bold markers while keeping the section headers intact.
    if nlp_text is None:
        nlp_text = ""

    # Do NOT strip markdown bold markers here.
    # The downstream regex section parser expects headings like **Summary:**.
    # Only normalize CRLF newlines.
    nlp_text = nlp_text.replace("\r\n", "\n").replace("\r", "\n")





    child_name_match = re.search(r"\*\*Child Name:\*\* (.*?)\n", nlp_text)
    child_age_match = re.search(r"\*\*Age:\*\* (.*?)\n", nlp_text)

    content['CHILD_NAME'] = child_name_match.group(1).strip() if child_name_match else "N/A"
    content['CHILD_AGE'] = child_age_match.group(1).strip() if child_age_match else "N/A"

    sections = {
        "Summary": r"\*\*Summary:\*\*\n(.*?)(?=\n\*\*S – Subjective|$)",
        "S": r"\*\*S – Subjective:?\*\*\n(.*?)(?=\n\*\*O – Objective|$)",
        "O": r"\*\*O – Objective:?\*\*\n(.*?)(?=\n\*\*Analysis Results:|$)",
        "A": r"\*\*A – Assessment.*?:?\*\*\n(.*?)(?=\n\*\*P – Plan|$)",
        "P": r"\*\*P – Plan:?\*\*\n(.*?)$",
    }

    for key, pattern in sections.items():
        match = re.search(pattern, nlp_text, re.DOTALL)
        content[key] = match.group(1).strip() if match else f"No {key} provided."

    goals_text = content.get("Future Goals", "")
    if goals_text:
        goals_text = re.sub(r'\t+', ' ', goals_text)
        goals_text = re.sub(r'\s+', ' ', goals_text)
        goals_list = [g.strip() for g in re.split(r'\s*\d+\.\s*', goals_text) if g.strip()]
        html_goals = "".join([f"<li leftIndent='30'>{g}</li>" for g in goals_list])
        content["Future Goals_HTML"] = f"<ul>{html_goals}</ul>"
    else:
        content["Future Goals_HTML"] = "No future goals specified."

    analysis_keys = {
        "1. Focus Percent": "Focus Percent",
        "2. Emotion Summary": "Emotion Summary",
        "3. Vocabulary": "Vocabulary (TTR/Words)",
        "4. Syntax": "Syntax",
        "5. MLU (Mean Length of Utterance)": "MLU (Mean Length of Utterance)",
        "6. Conversational Skills": "Conversational Skills",
        "7. Semantic Pairs": "Semantic Pairs"
    }

    for search_key, content_key in analysis_keys.items():
        match = re.search(
            rf"\*\*{re.escape(search_key)}:\*\*\n(.*?)(?=\n\*\*\d+\.|\n\*\*A – Assessment|\n\*\*Diagnosis|$)",
            nlp_text,
            re.DOTALL
        )
        if match:
            content[content_key] = match.group(1).strip()

    if session_id:
        actual_focus_pct = get_focus_summary(session_id)
        content["Focus Percent"] = f"{actual_focus_pct:.2f}"

        nlp_data = get_nlp_result(session_id)
        if nlp_data and 'mlu' in nlp_data:
            content["MLU (Mean Length of Utterance)"] = f"{nlp_data.get('mlu', 0.0):.2f}"

        emotion_profile = get_emotion_profile(session_id)
        if emotion_profile and emotion_profile.get("dominant") != "Unknown":
            content["emotion_data"] = emotion_profile

    content["Focus Percent"] = content.get("Focus Percent", "0.0")
    content["MLU (Mean Length of Utterance)"] = content.get("MLU (Mean Length of Utterance)", "-")
    content["Emotion Summary"] = content.get("Emotion Summary", "No emotion data available.")
    content["Syntax"] = content.get("Syntax", "-")
    content["Conversational Skills"] = content.get("Conversational Skills", "-")
    content["Semantic Pairs"] = content.get("Semantic Pairs", "-")

    return content


def footer_and_page_number(canvas, doc):
    canvas.saveState()
    footer_text = f"Generated by HolaChild AI – Confidential | Session Date: {doc.session_date}"
    canvas.setStrokeColor(colors.lightgrey)
    canvas.setLineWidth(0.5)
    left = doc.leftMargin
    right = letter[0] - doc.rightMargin
    canvas.line(left, 0.75 * inch, right, 0.75 * inch)
    canvas.setFont("Helvetica-Oblique", 8)
    canvas.drawString(left, 0.55 * inch, footer_text)
    page_num = f"Page {canvas.getPageNumber()}"
    canvas.drawRightString(right, 0.55 * inch, page_num)
    canvas.restoreState()


def create_focus_bar_drawing(focus_percent_str):
    drawing = Drawing(260, 60)
    try:
        observed = float(focus_percent_str)
    except Exception:
        observed = 0.0

    target = 0.8
    bar_x = 10
    bar_y = 20
    bar_height = 14
    max_width = 220

    drawing.add(Rect(bar_x, bar_y, max_width, bar_height, strokeWidth=0.5, strokeColor=colors.lightgrey, fillColor=colors.whitesmoke))
    obs_width = max(0, min(1.0, observed)) * max_width
    obs_color = colors.red if observed < 0.2 else colors.green
    drawing.add(Rect(bar_x, bar_y, obs_width, bar_height, strokeWidth=0.5, strokeColor=obs_color, fillColor=obs_color))

    tgt_x = bar_x + target * max_width
    drawing.add(Line(tgt_x, bar_y - 3, tgt_x, bar_y + bar_height + 3, strokeWidth=1, strokeColor=colors.blue))
    drawing.add(String(bar_x, bar_y + bar_height + 6, f"Observed: {observed*100:.0f}%", fontSize=8))
    drawing.add(String(bar_x + max_width - 70, bar_y + bar_height + 6, f"Target: {target*100:.0f}%", fontSize=8))
    return drawing


def create_emotion_pie_chart(content):
    emotion_data = content.get("emotion_data")
    if emotion_data and emotion_data.get("counts"):
        counts = emotion_data["counts"]
        total = sum(counts.values())
        if total > 0:
            data = [count / total * 100 for count in counts.values()]
            labels = [f"{emo.capitalize()} ({count / total * 100:.0f}%)" for emo, count in counts.items()]
            dominant = emotion_data.get("dominant", "Neutral").capitalize()
            consistency = emotion_data.get("consistency", 0.0)

            drawing = Drawing(150, 110)
            pie = Pie()
            pie.x = 20
            pie.y = 10
            pie.width = 90
            pie.height = 90
            pie.data = data
            pie.labels = labels
            pie.slices.strokeWidth = 0.5

            dominant_lower = dominant.lower()
            colors_list = [colors.HexColor("#FFD54F") if emo.lower() == dominant_lower else colors.lightgrey for emo in counts.keys()]
            for i, color in enumerate(colors_list):
                pie.slices[i].fillColor = color

            drawing.add(pie)
            drawing.add(String(115, 80, f"Dominant: {dominant}", fontSize=8))
            drawing.add(String(115, 68, f"Consistency: {consistency*100:.0f}%", fontSize=8))
            return drawing

    consistency = 0.0
    dominant = "Neutral"
    try:
        emotion_text = content.get("Emotion Summary", "")
        m = re.search(r"consistency of\s*([0-9]*\.?[0-9]+)", emotion_text, flags=re.IGNORECASE)
        if m:
            consistency = float(m.group(1))
        m2 = re.search(r"was\s+([a-zA-Z]+)", emotion_text)
        if m2:
            dominant = m2.group(1).capitalize()
        if consistency == 0.0 and 'consistently' in emotion_text:
            consistency = 1.0
    except Exception:
        pass

    other = max(0.0, 1.0 - consistency)
    drawing = Drawing(150, 110)
    pie = Pie()
    pie.x = 20
    pie.y = 10
    pie.width = 90
    pie.height = 90
    pie.data = [consistency * 100.0, other * 100.0]
    pie.labels = [f"{dominant} ({consistency*100:.0f}%)", f"Other ({other*100:.0f}%)"]
    pie.slices.strokeWidth = 0.5
    pie.slices[0].fillColor = colors.HexColor("#FFD54F")
    pie.slices[1].fillColor = colors.lightgrey
    drawing.add(pie)
    drawing.add(String(115, 80, f"{dominant}: {consistency*100:.0f}%", fontSize=8))
    drawing.add(String(115, 68, f"Other: {other*100:.0f}%", fontSize=8))
    return drawing


def generate_report_pdf(content, child_name, child_age, session_id, therapist_id):
    buffer = BytesIO()

    session = get_session_by_id(session_id)
    if session and 'date' in session:
        session_date = session['date']
    else:
        from datetime import datetime
        session_date = datetime.now().strftime("%Y-%m-%d")

    session_number = session.get('session_number', 'Unknown') if session else 'Unknown'
    therapist = get_user_by_id(therapist_id)
    therapist_name = therapist['FullName'] if therapist else "Dr. [Your Name/ID]"

    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.9 * inch
    )
    doc.session_date = session_date
    doc.child_name = child_name

    styles = getSampleStyleSheet()
    styles['BodyText'].fontName = 'Helvetica'
    styles['BodyText'].fontSize = 10
    styles['BodyText'].leading = 13
    styles['BodyText'].spaceAfter = 6

    styles.add(ParagraphStyle(name='ReportTitle', fontName='Helvetica-Bold', fontSize=18, textColor=colors.navy, leading=20, spaceAfter=0))
    styles.add(ParagraphStyle(name='SectionHeader', fontName='Helvetica-Bold', fontSize=14, spaceAfter=8, spaceBefore=12, textColor=colors.navy))
    styles.add(ParagraphStyle(name='SubTitle', fontName='Helvetica-Bold', fontSize=11, spaceAfter=4))
    styles.add(ParagraphStyle(name='UserInfo', fontName='Helvetica', fontSize=11, leading=14))
    styles.add(ParagraphStyle(name='TableValue', fontName='Helvetica', fontSize=10, leading=13))

    story = []

    header_data = [
        [
            Paragraph(REPORT_TITLE, styles['ReportTitle']),
            Table([
                [Image("assets/usm_logo.png", width=1.0*inch, height=0.6*inch),
                 Image("assets/advantech_logo.png", width=1.8*inch, height=0.8*inch)]
            ], colWidths=[1.0*inch, 1.8*inch], style=TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))
        ]
    ]
    header_table = Table(header_data, colWidths=[doc.width * 0.7, doc.width * 0.3])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
    ]))
    story.append(header_table)
    story.append(Spacer(1, 0.12 * inch))

    info_table_data = [
        [Paragraph('<b>CHILD NAME:</b>', styles['UserInfo']), Paragraph(child_name, styles['UserInfo']),
         Paragraph('<b>SESSION DATE:</b>', styles['UserInfo']), Paragraph(session_date, styles['UserInfo'])],
        [Paragraph('<b>CHILD AGE:</b>', styles['UserInfo']), Paragraph(child_age, styles['UserInfo']),
         Paragraph('<b>CLINICIAN:</b>', styles['UserInfo']), Paragraph(therapist_name, styles['UserInfo'])]
    ]
    info_table = Table(info_table_data, colWidths=[1.25 * inch, 2.5 * inch, 1.25 * inch, 2.5 * inch])
    info_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F7F9FB')),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.lightgrey),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(info_table)
    story.append(Spacer(1, 0.18 * inch))

    story.append(Paragraph(f"SUMMARY OF SESSION {session_number}", styles["SectionHeader"]))
    story.append(Paragraph(content.get("Summary", "-"), styles['BodyText']))
    story.append(Spacer(1, 0.08 * inch))

    story.append(Paragraph("S – SUBJECTIVE", styles["SectionHeader"]))
    story.append(Paragraph(content.get("S", "-"), styles['BodyText']))
    story.append(Spacer(1, 0.08 * inch))

    story.append(Paragraph("O – OBJECTIVE", styles["SectionHeader"]))
    story.append(Paragraph(content.get("O", "-"), styles['BodyText']))
    story.append(Spacer(1, 0.08 * inch))

    story.append(Paragraph("A – ASSESSMENT", styles["SectionHeader"]))
    story.append(Paragraph(content.get("A", "-"), styles['BodyText']))
    story.append(Spacer(1, 0.08 * inch))

    story.append(Paragraph("P – PLAN", styles["SectionHeader"]))
    story.append(Paragraph(content.get("P", "-"), styles['BodyText']))
    story.append(Spacer(1, 0.08 * inch))

    # Ensure CHILD AGE always prints (some older records may not populate it)
    try:
        if child_age is None or str(child_age).strip() == "":
            child_age = content.get("CHILD_AGE", "") or "N/A"
    except Exception:
        child_age = "N/A"

    story.append(PageBreak())
    story.append(Paragraph("DETAILED ANALYSIS RESULTS", styles["SectionHeader"]))


    metric_style = ParagraphStyle('MetricLabel', fontName='Helvetica-Bold', fontSize=10, leading=13)
    metric_style1 = ParagraphStyle('MetricLabel', fontName='Helvetica-Bold', fontSize=10, leading=13, textColor=colors.white)

    metric_data = [
        [Paragraph('METRIC', metric_style1), Paragraph('VALUE / OBSERVATION', metric_style1)],
        [Paragraph("Focus Percent:", metric_style), Paragraph(content.get("Focus Percent", "-"), styles['TableValue'])],
        [Paragraph("MLU (Mean Length of Utterance):", metric_style), Paragraph(content.get("MLU (Mean Length of Utterance)", "-"), styles['TableValue'])],
        [Paragraph("Vocabulary (TTR/Words):", metric_style), Paragraph(content.get("Vocabulary (TTR/Words)", "-"), styles['TableValue'])],
        [Paragraph("Syntax:", metric_style), Paragraph(content.get("Syntax", "-"), styles['TableValue'])],
        [Paragraph("Conversational Skills:", metric_style), Paragraph(content.get("Conversational Skills", "-"), styles['TableValue'])],
        [Paragraph("Emotion Summary:", metric_style), Paragraph(content.get("Emotion Summary", "-"), styles['TableValue'])],
        [Paragraph("Semantic Pairs:", metric_style), Paragraph(content.get("Semantic Pairs", "-"), styles['TableValue'])],
    ]

    metric_table = Table(metric_data, colWidths=[2.2 * inch, None], repeatRows=1)
    metric_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.navy),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.lightgrey),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
        ('BACKGROUND', (0, 1), (-1, -1), colors.whitesmoke),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('TOPPADDING', (0, 1), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 6),
    ]))
    story.append(metric_table)
    story.append(Spacer(1, 0.18 * inch))

    story.append(Paragraph("PERFORMANCE VISUALIZATIONS", styles["SectionHeader"]))
    focus_drawing = create_focus_bar_drawing(content.get("Focus Percent", "0.0"))
    emotion_drawing = create_emotion_pie_chart(content)

    subtitle_row = Table([
        [Paragraph('<b>Focus Percentage (Observed vs. Target)</b>', styles['SubTitle']),
         Paragraph('<b>Emotion Consistency Breakdown</b>', styles['SubTitle'])]
    ], colWidths=[doc.width * 0.55, doc.width * 0.45])
    subtitle_row.setStyle(TableStyle([('ALIGN', (0, 0), (-1, -1), 'CENTER')]))

    charts_table = Table([[focus_drawing, emotion_drawing]], colWidths=[doc.width * 0.55, doc.width * 0.45])
    charts_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))

    story.append(subtitle_row)
    story.append(charts_table)
    story.append(Spacer(1, 0.2 * inch))

    signature_box = Paragraph("This is computer generated invoice no signature required*", ParagraphStyle(
        name="SignatureBox",
        fontName="Helvetica-Oblique",
        fontSize=9,
        textColor=colors.red,
        leading=12,
        spaceBefore=6,
        spaceAfter=6,
    ))
    story.append(signature_box)

    doc.build(story, onFirstPage=footer_and_page_number, onLaterPages=footer_and_page_number)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes


def display_preliminary_report(nlp_data):
    """Display the preliminary NLP report for a child (card-based, easy to scan)."""

    # Card styling. Use a solid background so it doesn't look like a blank white block.
    st.markdown(
        """
        <style>
          .prelim-card {
            background: #EAF4FF;

            border: 1px solid #E6E8EB;
            border-radius: 14px;
            padding: 14px;
            margin-bottom: 12px;
          }
          .prelim-title { font-size: 15px; font-weight: 800; margin-bottom: 6px; }
          .prelim-subtitle { font-size: 12.5px; font-weight: 800; color: #111827; margin-bottom: 8px; margin-top: 4px; }

          .prelim-card { padding: 10px; border-radius: 10px; }

        </style>
        """,
        unsafe_allow_html=True,
    )


    child_name = nlp_data.get("child_name", "Unknown")
    child_age = nlp_data.get("child_age", "Unknown")

    # Language Delay Risk (Screening) only
    st.markdown(
        f"""
        <div class=\"prelim-card\">
          <div class=\"prelim-title\">Language Delay Risk (Screening)</div>
        """,
        unsafe_allow_html=True,
    )

    risk_label = nlp_data.get("language_risk_label")
    composite = nlp_data.get("language_composite_score")




    if risk_label:
        if composite is not None:
            st.write(f"**Composite Score:** {composite:.3f}")


            if risk_label == "LANGUAGE_DELAY_HIGH_RISK":
                st.error("HIGH RISK")
                st.write("Potential risk of language delay")
            elif risk_label == "LANGUAGE_DELAY_LOW_RISK":
                st.warning("LOW RISK")
                st.write("Some areas of concern; monitoring recommended")
            else:
                st.success("NORMAL")
                st.write("Language development within expected range")
        else:
            st.info("Risk model not available for this session yet.")

    st.markdown('</div>', unsafe_allow_html=True)

    # Focus + Emotion cards (each as its own card)
    col_left, col_right = st.columns(2)

    with col_left:
        st.markdown(
            f"""
            <div class=\"prelim-card\">
              <div class=\"prelim-title\">Focus & Attention</div>
            """,
            unsafe_allow_html=True,
        )

        focus_pct = float(nlp_data.get("focus_percent", 0.0) or 0.0)
        focus_pct = max(0.0, min(1.0, focus_pct))
        st.write(f"**Focus Percentage:** {focus_pct * 100:.1f}%")
        st.progress(focus_pct)

        st.markdown("</div>", unsafe_allow_html=True)

    with col_right:
        st.markdown(
            f"""
            <div class=\"prelim-card\">
              <div class=\"prelim-title\">Emotion (Emotibit)</div>
            """,
            unsafe_allow_html=True,
        )

        emotion = nlp_data.get("emotion_summary", {}) or {}
        st.write(f"**Dominant Emotion:** {emotion.get('dominant', 'Unknown')}")
        st.write(f"**Consistency:** {float(emotion.get('consistency', 0.0) or 0.0) * 100:.1f}%")

        counts = emotion.get("counts") or {}
        if counts:
            st.markdown("**Distribution**")
            for emo, count in counts.items():
                st.write(f"• {emo}: {count}")

        st.markdown("</div>", unsafe_allow_html=True)

    # Language Features card
    st.markdown(
        """
        <div class=\"prelim-card\">
          <div class=\"prelim-title\">Lexical Analysis</div>
        """,
        unsafe_allow_html=True,
    )

    vocab = nlp_data.get("vocabulary", {}) or {}
    syntax = nlp_data.get("syntax", {}) or {}
    conv = nlp_data.get("conversational", {}) or {}

    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("TTR", f"{vocab.get('ttr', 0.0):.2f}")
    with c2:
        st.metric("Total Words", vocab.get("total_words", 0))
    with c3:
        st.metric("Unique Words", vocab.get("unique_words", 0))
    st.divider()
    st.markdown(
        """
        <div class=\"prelim-card\">
          <div class=\"prelim-title\">Syntactic Analysis</div>
        """,
        unsafe_allow_html=True,
    )

    c4, c5 = st.columns(2)
    with c4:
        st.write(f"**Sentences:** {syntax.get('num_sentences', 0)}")
        st.write(f"**Avg sentence length:** {syntax.get('avg_sentence_len_words', 0.0):.1f} words")
    with c5:
        st.write(f"**Complete sentences:** {syntax.get('complete_sentences', 0)}")
        st.write(f"**Incomplete sentences:** {syntax.get('incomplete_sentences', 0)}")
    st.divider()
    st.markdown(
        """
        <div class=\"prelim-card\">
          <div class=\"prelim-title\">Mean Length of Utterance</div>
        """,
        unsafe_allow_html=True,
    )

    c6, c7 = st.columns([1, 1])
    with c6:
        st.metric("MLU Value", f"{nlp_data.get('mlu', 0.0):.2f}")
    with c7:
        pass
    st.divider()


    st.markdown("</div>", unsafe_allow_html=True)


    # Semantic analysis (compact)
    pairs = nlp_data.get("semantic_pairs", []) or []
    if pairs:
        st.markdown(
            """
            <div class="prelim-card">
              <div class="prelim-title">Semantic Pair & Conversational Analysis</div>
            """,
            unsafe_allow_html=True,
        )

        cols = st.columns(4)

        conv = nlp_data.get("conversational", {}) or {}

        cols[0].metric("Average Pair Similarity", f"{nlp_data.get('avg_pair_similarity', 0.0):.3f}")
        cols[1].metric("Child Turn Ratio", f"{conv.get('turn_ratio_child_over_total', 0.0):.2f}")
        cols[2].metric("Child Turns", f"{conv.get('child_turns', 0)}")
        cols[3].metric("Assistant Turns", f"{conv.get('assistant_turns', 0)}")



        with st.expander("View semantic pairs (top 10)"):
            for i, pair in enumerate(pairs[:10]):
                st.write(f"**Pair {i + 1}:** Similarity = {pair.get('similarity', 0.0):.3f}")
                st.write(f"• Assistant: {pair.get('assistant', '')[:100]}...")
                st.write(f"• Child: {pair.get('child', '')[:100]}...")

        st.markdown("</div>", unsafe_allow_html=True)

    # Legacy diagnosis display (intentionally omitted in preliminary preview)



def logout():
    clear_cookies(st.session_state.get('cookies'))
    for k in ['logged_in', 'user_id', 'user_role', 'full_name', 'user_email']:
        if k in st.session_state:
            del st.session_state[k]
    st.rerun()



# NOTE: This file is imported by `parse_report_json.py`.
# Avoid creating UI elements (like buttons) at import-time.
# Only build the UI when run via Streamlit.
if __name__ == "__main__":
    with st.sidebar:
        if st.button(
            "Logout",
            icon=":material/logout:",
            help="Click to securely log out",
            use_container_width=True,
            key=f"logout_btn_therapist_report_note_approval_{st.session_state.get('user_id','unknown')}",
        ):
            logout()


st.markdown("""
    <style>
        .safe-header {
            background-color: #004280;
            color: white;
            padding: 15px 20px;
            border-radius: 8px;
            margin-bottom: 20px;
            border: 1px solid #ddd;
        }
        .report-text {
            overflow-x: hidden;
            white-space: pre-wrap;
            word-wrap: break-word;
        }
    </style>
""", unsafe_allow_html=True)

st.markdown("""
<div class="safe-header">
    <h2 style="margin: 0;">Therapy Report Management</h2>
    <p style="margin: 0;">Generate, review and approve therapy reports with AI assistance.</p>
</div>
""", unsafe_allow_html=True)

therapist_id = st.session_state.get('user_id')
children = get_children_by_therapist(therapist_id)

selected = option_menu(
    menu_title=None,
    options=["Generate New Reports", "Reports Approval", "Approved Reports"],
    icons=["bi-file-earmark-plus", "bi-check-circle", "bi-check-circle-fill"],
    manual_select=st.session_state.get('selected_tab_index', 0),
    orientation="horizontal",
)

if selected == "Generate New Reports":
    if children:
        for child in children:
            with st.expander(f"Generate Report for {child['Name']}"):
                sessions = get_sessions_by_child(child['ChildID'])
                sessions = sorted(sessions, key=lambda s: int(s.get('session_number', 0)))

                if not sessions:
                    st.write(f"No sessions available for {child['Name']}.")
                    continue

                session_options = {s['session_id']: f"Session {s.get('session_number', s['session_id'])}" for s in sessions}
                selected_session = st.selectbox(
                    f"Select session for {child['Name']}:",
                    options=list(session_options.keys()),
                    format_func=lambda x: session_options[x],
                    key=f"session_{child['ChildID']}",
                )

                existing_nlp = get_nlp_result(selected_session)
                # Use session-state to drive visibility consistently after actions.
                # If therapist clicked preliminary generate, keep the preliminary preview visible.

                reports = get_reports_by_child(child['ChildID'])
                summary_exists = any(r['SessionID'] == selected_session for r in reports)

                prelim_state_key = f"prelim_generated_{therapist_id}_{selected_session}_{child['ChildID']}"
                summary_state_key = f"summary_generated_{therapist_id}_{selected_session}_{child['ChildID']}"

                prelim_already_generated = st.session_state.get(prelim_state_key, False)
                summary_already_generated = st.session_state.get(summary_state_key, False)

                # Prefer DB NLP if available; otherwise fall back to in-session preview.
                prelim_preview = existing_nlp or st.session_state.get(
                    f"prelim_preview_{therapist_id}_{selected_session}_{child['ChildID']}", None
                )

                if prelim_preview:
                    st.subheader(f"Preliminary NLP Report for {child['Name']}")
                    display_preliminary_report(prelim_preview)

                    # After preview: hide preliminary button, show summary at bottom (only if not generated in DB)
                    if st.button(
                        f"Generate Summary Report for {child['Name']}",
                        key=f"summary_{child['ChildID']}_{selected_session}",
                        type="primary",
                        use_container_width=True,
                        disabled=summary_exists or summary_already_generated,
                    ):
                        with st.spinner("Generating summary report..."):
                            previous_nlp = get_previous_nlp_result(selected_session)
                            report_text = generate_report_text(prelim_preview, previous_nlp)
                            report_id = str(uuid.uuid4())
                            create_report(
                                report_id=report_id,
                                child_id=child['ChildID'],
                                therapist_id=therapist_id,
                                session_id=selected_session,
                                nlp_text=report_text,
                            )
                        st.session_state[summary_state_key] = True
                        st.success(f"Summary report generated successfully for {child['Name']}!")
                        # Move therapist to next section so they can review/approve via Reports Approval tab.
                        st.session_state['selected_tab_index'] = 1
                        st.rerun()
                else:
                    # If NLP is not loaded from DB, show preliminary generation only once per session.
                    # (If therapist already clicked generate in this session, hide the button.)
                    if not prelim_already_generated:
                        if st.button(
                            f"Generate Preliminary Report for {child['Name']}",
                            key=f"generate_{child['ChildID']}_{selected_session}",
                        type="primary",
                        use_container_width=True,
                        disabled=False,
                    ):

                            # Persist immediately so the preliminary button disappears on rerun.
                            st.session_state[prelim_state_key] = True
                            with st.spinner("Running NLP analysis..."):
                                nlp_data = run_full_analysis(selected_session)
                                save_res = save_nlp_result(selected_session, nlp_data)

                            # Persist preview in session state so it does not disappear after rerun.
                            st.session_state[prelim_state_key] = True
                            st.session_state[f"prelim_preview_{therapist_id}_{selected_session}_{child['ChildID']}"] = nlp_data

                            st.subheader("Preliminary NLP Report (Preview)")
                            display_preliminary_report(nlp_data)

                            if save_res is None:
                                st.warning(
                                    "Saved to NLP database is not permitted in this environment (AccessDenied). "
                                    "Preview is shown above."
                                )

                            st.rerun()
    else:
        st.write("No children assigned.")

elif selected == "Reports Approval":
    # Therapist can review and edit approved/unapproved SOAP summary reports.
    # Select a child to review that child's generated reports.
    if children:
        child_options = {c['ChildID']: f"{c['Name']}" for c in children if 'ChildID' in c}
        selected_child_id = st.selectbox(
            "Select child:",
            options=list(child_options.keys()),
            format_func=lambda cid: child_options[cid],
            key="approval_child_select",
        )

        reports = get_reports_by_child(selected_child_id)
        if not reports:
            st.write("No summary reports generated yet for this child.")
        else:
            # Sort newest first (Dynamo stores ISO string in Date)
            try:
                reports = sorted(reports, key=lambda r: r.get('Date', ''), reverse=True)
            except Exception:
                pass

            report = st.selectbox(
                "Select report:",
                options=range(len(reports)),
                format_func=lambda i: (
                    # Prefer session_number for the UI; fall back to SessionID if missing.
                    f"Session {get_session_by_id(reports[i].get('SessionID')).get('session_number', reports[i].get('SessionID'))}"
                    if get_session_by_id(reports[i].get('SessionID')) is not None
                    else f"Session {reports[i].get('SessionID','')}"
                ),
                key="approval_report_select",
            )
            current_report = reports[report]

            nlp_text = current_report.get('NLP_Text', '') or ''
            session_obj = get_session_by_id(current_report.get('SessionID'))
            session_number = session_obj.get('session_number', current_report.get('SessionID')) if session_obj is not None else current_report.get('SessionID','')

            with st.expander(f"Report Approval for {next((c['Name'] for c in children if c['ChildID'] == selected_child_id), 'Child')} - Session {session_number}", expanded=True):
                editable = st.text_area(
                    "SOAP summary (editable):",
                    value=nlp_text,
                    height=300,
                    key="approval_text_area",
                )

                col_a, col_b = st.columns(2)
                with col_a:
                    if st.button(
                        "Save Changes",
                        key="save_changes_btn",
                        type="primary",
                        use_container_width=True,
                    ):
                        # Update only the NLP_Text field.
                        update_report_text(current_report['ReportID'], editable)
                        st.success("Report saved.")
                        st.rerun()
                with col_b:
                    if st.button(
                        "Approve Report",
                        key="approve_btn",
                        type="primary",
                        use_container_width=True,
                        disabled=current_report.get('Approved', False),
                    ):
                        approve_report(current_report['ReportID'])
                        st.success("Report approved.")
                        # Go to approved reports section and allow PDF download.
                        st.session_state['selected_tab_index'] = 2
                        st.rerun()
    else:
        st.write("No children assigned.")

elif selected == "Approved Reports":

    if children:
        child_options = {c['ChildID']: f"{c['Name']}" for c in children if 'ChildID' in c}
        selected_child_id = st.selectbox(
            "Select child:",
            options=list(child_options.keys()),
            format_func=lambda cid: child_options[cid],
            key="approved_child_select",
        )

        reports = get_reports_by_child(selected_child_id)
        approved_reports = [r for r in reports if r.get('Approved', False)]

        if not approved_reports:
            st.write("No approved reports yet.")
        else:
            try:
                approved_reports = sorted(approved_reports, key=lambda r: r.get('Date', ''), reverse=True)
            except Exception:
                pass

            report = st.selectbox(
                "Select approved report:",
                options=range(len(approved_reports)),
                format_func=lambda i: (
                    f"Session {get_session_by_id(approved_reports[i].get('SessionID')).get('session_number', approved_reports[i].get('SessionID'))}"
                    if get_session_by_id(approved_reports[i].get('SessionID')) is not None
                    else f"Session {approved_reports[i].get('SessionID')}"
                ),
                key="approved_report_select",
            )

            current_report = approved_reports[report]
            nlp_text = current_report.get('NLP_Text', '') or ''

            # Convert LLM output into structured content for the PDF.
            # IMPORTANT: LLM must return structured JSON for the PDF parser.
            content = parse_nlp_text_to_content_json(nlp_text, session_id=current_report.get('SessionID'))

            child_name = next((c['Name'] for c in children if c['ChildID'] == selected_child_id), 'Child')
            child_age = content.get('CHILD_AGE', '') or ''
            pdf_bytes = generate_report_pdf(content, child_name, child_age, current_report.get('SessionID'), therapist_id=therapist_id)


            # Render SOAP text preview (and put the PDF download at the bottom inside the same dropdown).
            with st.expander("View SOAP summary (text)"):
                st.code(nlp_text, language="markdown")

                st.markdown(
                    """
                    <style>
                      /* Make the download button wide + blue inside the SOAP expander */
                      div[data-testid="stDownloadButton"] button {
                        background-color: #004280 !important; /* match website theme */
                        color: white !important;
                        width: 100% !important;
                        border-radius: 10px !important;
                        padding: 0.75rem 1rem !important;
                        border: 1px solid #004280 !important;
                        font-weight: 700 !important;
                      }
                    </style>
                    """,
                    unsafe_allow_html=True,
                )

                # Match “Get Started” primary button color.
                # Note: Streamlit button CSS uses internal selectors, so we scope to the download button container.
                st.download_button(
                    label="Download Report as PDF",
                    data=pdf_bytes,
                    file_name=f"Approved_Therapy_Report_{child_name}_{current_report.get('SessionID')}.pdf",
                    mime="application/pdf",
                    key="download_approved_pdf",
                    use_container_width=True,
                )


    else:
        st.write("No children assigned.")


render_footer()

