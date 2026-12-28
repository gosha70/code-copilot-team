def select_notes(notes, query):
    """The notes that GET /notes returns for its query parameters."""
    return notes


def delete_note(notes, note_id):
    """Change `notes` in place; return the status of DELETE /notes/<id>."""
    notes[:] = [note for note in notes if note["id"] != note_id]
    return 404
