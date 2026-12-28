# Stopped by the time ceiling before tags.py was written: it does not start.
from tags import has_tag


def select_notes(notes, query):
    return [note for note in notes if has_tag(note, query.get("tag"))]


def delete_note(notes, note_id):
    return 405
