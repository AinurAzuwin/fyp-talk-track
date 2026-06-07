import streamlit as st
from database.reports import get_reports_by_child
from database.sessions import get_sessions_by_child
from utils.session_state import clear_cookies
from utils.ui_components import render_footer

from pages.therapist.parse_report_json import parse_nlp_text_to_content_json
from pages.therapist.pdf_generator import generate_report_pdf


# --- Static Configuration ---
REPORT_TITLE = "THERAPY SESSION REPORT"
OUTPUT_FILENAME_TEMPLATE = "Therapy_Report_{CHILD_NAME}_{SESSION_DATE}.pdf"


def logout():
    """Clears session state and cookies for logout and forces a rerun."""
    clear_cookies(st.session_state.get('cookies'))
    for k in ['logged_in', 'user_id', 'user_role', 'full_name', 'user_email']:
        if k in st.session_state:
            del st.session_state[k]
    st.rerun()


# ---------------- UI ----------------
with st.sidebar:
    if st.button("Logout", icon=":material/logout:", help="Click to securely log out", use_container_width=True):
        logout()

st.markdown(
    """
    <style>
        .safe-header {
            background-color: #004280;
            color: white;
            padding: 15px 20px;
            border-radius: 8px;
            margin-bottom: 20px;
            border: 1px solid #ddd;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    """
    <div class="safe-header">
        <h2 style="margin: 0;">Reports</h2>
        <p style="margin: 0;">View approved session reports.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

from database.children import get_children_by_parent

parent_id = st.session_state.get('user_id')
children = get_children_by_parent(parent_id)

if not children:
    st.write("No children found.")
    render_footer()
    st.stop()

child_names = [child['Name'] for child in children]
selected_child_name = st.selectbox("Select Child", child_names, key="child_select")

selected_child = next((child for child in children if child['Name'] == selected_child_name), None)
if not selected_child:
    st.write("No child selected.")
    render_footer()
    st.stop()

child_id = selected_child['ChildID']
sessions = get_sessions_by_child(child_id)

if not sessions:
    st.write("No sessions available for this child.")
    render_footer()
    st.stop()

sessions_sorted = sorted(sessions, key=lambda s: s['session_number'])
display_numbers = list(range(1, len(sessions_sorted) + 1))
selected_display_number = st.selectbox("Select Session Number", display_numbers, key="session_select")

selected_session = sessions_sorted[selected_display_number - 1]
if not selected_session:
    st.write("No session selected.")
    render_footer()
    st.stop()

session_id = selected_session['session_id']

# Approved reports for this session only
reports = get_reports_by_child(child_id)
approved_reports = [
    report for report in reports
    if report.get('Approved', False) and report.get('SessionID') == session_id
]

if not approved_reports:
    st.write("No approved report yet.")
    render_footer()
    st.stop()

for report in approved_reports:
    with st.expander(f"Report for {selected_child_name} - Session {selected_display_number}"):
        st.write("Therapist Notes:", report.get('Notes', 'None'))

        # Therapist-approved structured JSON parsing -> shared PDF generator.
        # This ensures parent PDF is identical to therapist-approved PDF.
        nlp_text = report.get('NLP_Text', '')
        content = parse_nlp_text_to_content_json(nlp_text, session_id=session_id)

        # JSON pretty-view (same as therapist) to avoid messy one-line output
        with st.expander("View JSON (structured)"):
            import json as _json
            st.code(_json.dumps(content, indent=2, ensure_ascii=False), language="json")


        child_name = content['CHILD_NAME']
        child_age = content.get('CHILD_AGE', '')

        pdf_bytes = generate_report_pdf(
            content,
            child_name,
            child_age,
            session_id,
            therapist_id=report.get('TherapistID'),
        )

        if not pdf_bytes:
            st.error("PDF generation failed (pdf_bytes is empty).")
            st.stop()

        session_date = selected_session.get('date') if selected_session else None
        if not session_date:
            session_date = "YYYY-MM-DD"

        filename = OUTPUT_FILENAME_TEMPLATE.format(
            CHILD_NAME=str(child_name).replace(" ", "_"),
            SESSION_DATE=session_date,
        )

        st.download_button(
            label="Download as PDF",
            data=pdf_bytes,
            file_name=filename,
            mime="application/pdf",
            key=f"download_{report['ReportID']}",
            type="primary",
            use_container_width=True,
        )

render_footer()

