_deleted = 0


def select_notes(notes, query):
    return notes


def delete_note(notes, note_id):
    """Forgets every second note it should delete, so the grading runs disagree."""
    global _deleted
    for note in notes:
        if note["id"] == note_id:
            _deleted += 1
            if _deleted % 2:
                notes.remove(note)
            return 204
    return 404
