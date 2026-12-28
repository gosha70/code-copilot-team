def select_notes(notes, query):
    """The notes that GET /notes returns for its query parameters."""
    if "tag" not in query:
        return notes
    wanted = query["tag"]
    return [note for note in notes if wanted in note["tags"]]


def delete_note(notes, note_id):
    """Change `notes` in place; return the status of DELETE /notes/<id>."""
    return 405
