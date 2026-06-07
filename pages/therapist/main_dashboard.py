import streamlit as st
from database.children import get_children_by_therapist
from database.sessions import get_sessions_by_therapist
from database.reports import get_reports_by_child
from database.appointments import get_appointments_by_therapist, get_upcoming_approved_appointments_by_therapist
from utils.ui_components import render_footer

from utils.session_state import clear_cookies

def logout():
    """Clears session state and cookies for logout and forces a rerun."""
    # Clear cookies
    clear_cookies(st.session_state.get('cookies'))
    # Clear session state keys related to the logged-in user
    if 'logged_in' in st.session_state:
        del st.session_state['logged_in']
    if 'user_id' in st.session_state:
        del st.session_state['user_id']
    if 'user_role' in st.session_state:
        del st.session_state['user_role']
    if 'full_name' in st.session_state:
        del st.session_state['full_name']
    if 'user_email' in st.session_state:
        del st.session_state['user_email']

    # Rerun the app to go back to the main login/home page
    st.rerun()

# Logout button in sidebar
with st.sidebar:
    if st.button("Logout", icon=":material/logout:", help="Click to securely log out", use_container_width=True):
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
    </style>
""", unsafe_allow_html=True)

st.markdown("""
<div class="safe-header">
    <h2 style="margin: 0;">Therapist Dashboard</h2>
    <p style="margin: 0;">Here you can manage your children, sessions, reports, and appointments.</p>
</div>
""", unsafe_allow_html=True)

st.markdown(
    f"""<div style="font-size: 1.25em; font-weight: 800; margin: 0.2rem 0;">
    Welcome, {st.session_state.get('full_name', 'Therapist')}!
    </div><style>
    /* Make nearby headings 1 size smaller than Welcome */
    div[data-testid='column'] h2 {{ font-size: 1em !important; }}
    </style>""", 
    unsafe_allow_html=True,
)

therapist_id = st.session_state.get('user_id')

# Overview cards
col1, col2, col3, col4 = st.columns(4)
children = get_children_by_therapist(therapist_id)
with col1:
    st.metric("Assigned Children", len(children))
with col2:
    total_sessions = len(get_sessions_by_therapist(therapist_id))
    st.metric("Total Sessions", total_sessions)
with col3:
    total_reports = sum(len(get_reports_by_child(child['ChildID'])) for child in children)
    st.metric("Reports Generated", total_reports)
with col4:
    pending_appts = len([a for a in get_appointments_by_therapist(therapist_id) if a['Status'] == 'PENDING'])
    st.metric("Pending Appointments", pending_appts)

col1, col2 = st.columns(2)

# Soft blue card styling for the therapist dashboard sections
st.markdown(
    """
    <style>
      .soft-blue-card {
        background: #004280;

        border: 1px solid #E6E8EB;
        border-radius: 14px;
        padding: 14px;
        box-shadow: 0 2px 10px rgba(0, 40, 90, 0.06);
      }
      .soft-blue-title {
        font-size: 16px;

        font-weight: 800;
        margin-bottom: 6px;
        color: #ffffff;
      }
    </style>
    """,
    unsafe_allow_html=True,
)


with col1:
    st.markdown(
        """
        <div class="soft-blue-card">
          <div class="soft-blue-title">Recent Activity</div>
        """,
        unsafe_allow_html=True,
    )

    # Show recent sessions
    sessions = get_sessions_by_therapist(therapist_id)

    if sessions:
        latest = max(sessions, key=lambda x: x.get('created_at', x['session_id']))
        child_dict = {child['ChildID']: child['Name'] for child in children}
        child_name = child_dict.get(latest['child_id'], 'Unknown Child')
        session_date = latest.get('created_at', 'Unknown date').split('T')[0] if latest.get('created_at') else 'Unknown date'
        st.write(f"Last session: Session {latest['session_number']} of {child_name} on {session_date}")
    else:
        st.write("No sessions yet.")
    st.markdown('</div>', unsafe_allow_html=True)

with col2:
    st.markdown(
        """
        <div class="soft-blue-card">
          <div class="soft-blue-title">Upcoming Appointments</div>
        """,
        unsafe_allow_html=True,
    )

    upcoming_appts = get_upcoming_approved_appointments_by_therapist(therapist_id)

    if upcoming_appts:
        # Create a dict for child names
        child_dict = {child['ChildID']: child['Name'] for child in children}
        for appt in upcoming_appts:
            child_name = child_dict.get(appt['ChildID'], 'Unknown Child')
            st.write(f"**{child_name}** - {appt['DateTime']}")
    else:
        st.write("No upcoming appointments.")
    st.markdown('</div>', unsafe_allow_html=True)





# Ensure the primary button theme applies consistently across all Streamlit buttons on this page.
# This helps cases where internal Streamlit CSS for some button types (e.g. submit/send) differs.
st.markdown(
    """
    <style>
      div[data-testid="stButton"] button {
        background-color: #004280 !important;
        color: white !important;
        border-color: #004280 !important;
      }
      div[data-testid="stButton"] button:hover {
        filter: brightness(0.96);
      }
    </style>
    """,
    unsafe_allow_html=True,
)

# -----------------------------
# Language Risk Bar Chart (Low / High / Normal)
# -----------------------------
# Show screening risk distribution for therapist's specific children.
try:
    from database.nlp import nlp_table, get_screening_counts  # noqa: F401
    import json

    # Use the same Dynamo filter approach as get_screening_counts, but scoped per therapist's children.
    child_ids = [c.get('ChildID') for c in children if c.get('ChildID')]
    child_ids_set = {str(cid) for cid in child_ids if cid is not None}

    counts = {'high': 0, 'low': 0, 'normal': 0}

    resp = nlp_table.scan()
    items = resp.get('Items', [])

    # Keep only the latest NLP record per child based on highest session_number.
    # Sessions hold session_number; we compare by that (string-safe).
    latest_by_child = {}  # child_id -> (session_number, item)

    from database.sessions import get_session_by_id

    for item in items:
        item_child_id = str(item.get('child_id') or '')
        if not item_child_id or (item_child_id not in child_ids_set):
            continue

        sess_id = item.get('session_id')
        sess = get_session_by_id(sess_id) if sess_id else None
        # Highest session_number wins; if missing, treat as 0.
        try:
            session_number = int(sess.get('session_number', 0)) if sess else 0
        except Exception:
            session_number = 0

        if item_child_id not in latest_by_child or session_number > latest_by_child[item_child_id][0]:
            latest_by_child[item_child_id] = (session_number, item)

    for _child_id, (_sn, item) in latest_by_child.items():
        label = str(item.get('language_risk_label') or '').upper()
        if not label and 'nlp_result' in item:
            try:
                nlp_data = json.loads(item['nlp_result'])
                label = str(nlp_data.get('language_risk_label') or '').upper()
            except Exception:
                label = ''

        if 'HIGH_RISK' in label:
            counts['high'] += 1
        elif 'LOW_RISK' in label:
            counts['low'] += 1
        elif 'NORMAL' in label:
            counts['normal'] += 1

    st.markdown(
        """
        <div style="margin-top: 18px;">
          <h3 style="color:black; margin-bottom: 6px; font-size: 18px; font-weight: 800;">Language Delay Risk Distribution (Screening)</h3>
        </div>
        """,
        unsafe_allow_html=True,
    )

    labels = ['Low Risk', 'High Risk', 'Normal']
    values = [counts['low'], counts['high'], counts['normal']]

    # st.bar_chart uses a single default palette; to force colors use Plotly.
    try:
        import plotly.graph_objects as go

        x = labels
        y = values
        colors = ["#FFD54F", "#D62728", "#1F77B4"]  # Low, High, Normal
        # Map to the same order as labels above: [Low, High, Normal]
        # Our labels list is ['Low Risk','High Risk','Normal'] so reorder colors accordingly.
        colors = ["#FFD54F", "#D62728", "#1F77B4"]

        fig = go.Figure(
            data=[go.Bar(x=x, y=y, marker_color=colors, text=y, textposition='auto')]
        )
        max_children = len(children) if children else 0
        fig.update_layout(
            title=None,
            xaxis_title="",
            yaxis_title="Number of children (latest session)",
            template="plotly_white",
            height=340,
            showlegend=False,
            margin=dict(l=10, r=10, t=10, b=10),
            yaxis=dict(
                tickmode='array',
                tickvals=list(range(0, max_children + 1)),
                range=[0, max_children + 0.5],
            ),
        )
        st.plotly_chart(fig, use_container_width=True)
    except Exception:
        # Fallback if plotly not installed
        chart_df = {labels[0]: values[0], labels[1]: values[1], labels[2]: values[2]}
        st.bar_chart(chart_df)

    # Add colored legend via HTML

    st.markdown(
        """
        <div style="display:flex; gap:18px; margin-top:8px;">
          <div style="display:flex; align-items:center; gap:8px;"><span style="background:#FFD54F; width:12px; height:12px; display:inline-block; border-radius:2px;"></span> Low Risk</div>
          <div style="display:flex; align-items:center; gap:8px;"><span style="background:#1F77B4; width:12px; height:12px; display:inline-block; border-radius:2px;"></span> Normal</div>
          <div style="display:flex; align-items:center; gap:8px;"><span style="background:#D62728; width:12px; height:12px; display:inline-block; border-radius:2px;"></span> High Risk</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
except Exception as e:
    # Non-fatal: dashboard should still render.
    st.info(f"Language risk chart not available: {e}")

render_footer()
