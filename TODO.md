# TODO

- [x] Add therapist ability to edit child details in **Assigned Children** section.
  - [x] Update `pages/therapist/child_profile_conversation_logs.py`:
    - [x] Change the “Close Details” button area to show **Close Details** and **Edit Details** side-by-side (Edit on the right).
    - [x] Add edit mode state (session_state) when Edit Details clicked.
    - [x] Render an edit form pre-filled with the selected child’s fields (Name, DOB, IC Number, Gender, Language Background, Diagnosis, etc.).
    - [x] Save changes using `database.children.update_child()`.
    - [x] Add Cancel that exits edit mode without saving.
    - [x] Ensure Close Details still exits the details view.



