"""Revisable drafts and final phrase accounting, independent of the desktop."""
import re

def clean_text(text):
    # Text insertion must never submit a terminal/chat command through controls.
    return re.sub(r'\s+', ' ', ''.join(c if c.isprintable() or c.isspace() else '' for c in text)).strip()


class Composition:
    """Recognition state is separate from application text; no early commits."""
    def __init__(self):
        self.draft = ''
        self.phrases = 0
        self.characters = 0
        self.seen_ids = set()
        self.stop_requested = False
        self.reset_pending = False

    def request_stop(self):
        """Stop capture while retaining the draft until ASR supplies its final."""
        self.stop_requested = True
        self.reset_pending = False

    def reset_cancels(self):
        # A toolkit can reset its input context when the global Stop shortcut
        # runs. This is not a request to discard an in-flight final transcript.
        return bool(self.draft and not self.stop_requested)

    def preview(self, text):
        self.draft = clean_text(text)
        return (' ' if self.phrases else '') + self.draft

    def final(self, text, item_id=None):
        if item_id and item_id in self.seen_ids:
            return ''
        value = clean_text(text)
        self.draft = ''
        if not value:
            return ''
        output = (' ' if self.phrases else '') + value
        self.phrases += 1
        self.characters += len(output)
        if item_id:
            self.seen_ids.add(item_id)
        return output
