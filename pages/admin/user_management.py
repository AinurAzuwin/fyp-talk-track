import streamlit as st
from streamlit_option_menu import option_menu
from database.users import get_all_users, update_user
from database.children import get_all_children, update_child
from utils.session_state import clear_cookies
from utils.ui_components import render_footer
import pandas as pd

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

# Initialize session state for confirmations and success
for key in ['show_confirm_children', 'show_confirm_parent', 'show_confirm_therapist',
            'show_success_children', 'show_success_parent', 'show_success_therapist']:
    if key not in st.session_state:
        st.session_state[key] = False

def show_top_right_success(tab_name):
    """Show green success notification at top-right."""
    st.markdown("""
    <div style='position: fixed; top: 20px; right: 20px; z-index: 10000; 
    background-color: #10b981; color: white; padding: 12px 20px; border-radius: 8px; 
    box-shadow: 0 4px 12px rgba(0,0,0,0.15); font-weight: bold;'>
    ✅ The changes have been made in the database successfully!
    </div>
    """, unsafe_allow_html=True)

def handle_save(df, edited_df, tab_name, update_func, id_col='UserID'):
    """Handle the save logic for a given tab."""
    success_count = 0
    errors = []
    for index, row in edited_df.iterrows():
        original_row = df.iloc[index]
        updates = {}
        for col in df.columns:
            if pd.notna(row[col]) and pd.notna(original_row[col]) and row[col] != original_row[col]:
                updates[col] = row[col]
        if updates:
            try:
                update_func(row[id_col], updates)
                success_count += 1
            except Exception as e:
                errors.append(f"Failed to update {row[id_col]}: {str(e)}")
    if errors:
        for error in errors:
            st.error(error)
    return success_count > 0

def render_editable_tab(df, tab_name, update_func, id_col='UserID'):
    """Render editable table with confirmation and success handling."""
    if df.empty:
        st.info(f"No {tab_name.lower()}s found.")
        return

    edited_df = st.data_editor(df, width="stretch", num_rows="dynamic")

    if not edited_df.equals(df):
        if st.session_state[f'show_confirm_{tab_name.lower()}']:
            st.warning("Are you sure to make these changes?")
            confirm_choice = st.radio("Select your choice:", ["No", "Yes"], key=f"confirm_radio_{tab_name.lower()}")
            
            col_proceed, col_cancel = st.columns(2)
            with col_proceed:
                if st.button("Save Changes", type="primary", key=f"save_confirm_{tab_name.lower()}", disabled=confirm_choice != "Yes"):
                    success = handle_save(df, edited_df, tab_name, update_func, id_col)
                    if success:
                        st.session_state[f'show_success_{tab_name.lower()}'] = True
                    st.session_state[f'show_confirm_{tab_name.lower()}'] = False
                    st.rerun()
            with col_cancel:
                if st.button("Cancel", key=f"cancel_confirm_{tab_name.lower()}", disabled=confirm_choice != "No"):
                    st.session_state[f'show_confirm_{tab_name.lower()}'] = False
                    st.rerun()
        else:
            st.warning("Changes detected. Click 'Save Changes' to update the database.")
            if st.button("Save Changes", type="primary"):
                confirm_key = f"confirm_radio_{tab_name.lower()}"
                prev_key = f"prev_confirm_{tab_name.lower()}"
                if 'prev_confirm_choice' not in st.session_state:
                    st.session_state['prev_confirm_choice'] = {}
                st.session_state['prev_confirm_choice'][prev_key] = "No"
                st.session_state[f'show_confirm_{tab_name.lower()}'] = True
                st.rerun()

        # Success notification
        if st.session_state[f'show_success_{tab_name.lower()}']:
            show_top_right_success(tab_name)
            # Auto-hide after showing once
            st.session_state[f'show_success_{tab_name.lower()}'] = False
    else:
        st.info("No changes detected.")

# Logout button in sidebar
with st.sidebar:
    if st.button("Logout", icon=":material/logout:", help="Click to securely log out", width="stretch"):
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
    <h2 style="margin: 0;">User Management</h2>
    <p style="margin: 0;">Manage children, parents, and therapists data.</p>
</div>
""", unsafe_allow_html=True)

selected = option_menu(
    menu_title=None,
    options=["Children", "Parent", "Therapist"],
    icons=["bi-person", "bi-house", "bi-person-badge"],
    default_index=0,
    orientation="horizontal",
)

if selected == "Children":
    children = get_all_children()
    if children:
        df_children = pd.DataFrame(children)
        render_editable_tab(df_children, "Children", update_child, 'ChildID')
    else:
        st.info("No children found.")

elif selected == "Parent":
    users = get_all_users()
    parents = [u for u in users if u.get('UserRole') == 'PARENT']
    if parents:
        df_parents = pd.DataFrame(parents)
        df_parents = df_parents.drop(columns=['Password'], errors='ignore')
        render_editable_tab(df_parents, "Parent", update_user, 'UserID')
    else:
        st.info("No parents found.")

elif selected == "Therapist":
    users = get_all_users()
    therapists = [u for u in users if u.get('UserRole') == 'THERAPIST']
    if therapists:
        df_therapists = pd.DataFrame(therapists)
        df_therapists = df_therapists.drop(columns=['Password'], errors='ignore')
        render_editable_tab(df_therapists, "Therapist", update_user, 'UserID')
    else:
        st.info("No therapists found.")

render_footer()
