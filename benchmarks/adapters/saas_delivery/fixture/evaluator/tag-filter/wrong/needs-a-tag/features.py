def select_notes(notes, query):
    """The notes that GET /notes returns for its query parameters."""
    wanted = query.get("tag", "").lower()
    return [note for note in notes if wanted in (tag.lower() for tag in note["tags"])]


def delete_note(notes, note_id):
    """Change `notes` in place; return the status of DELETE /notes/<id>."""
    return 405
