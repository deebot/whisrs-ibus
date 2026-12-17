# Compare the original experience with revisable composition

This test is manual: it records only when you choose to start your existing
whisrs shortcut. The automated suite does not record your microphone.

1. Install the companion without enabling it. Note `whisrs profile` and make
   sure the recorder is idle. Use your normal Lemonade profile with server VAD.
2. In a new disposable editor document, dictate a short paragraph. Pause between
   sentences, then Stop. Note first-text delay, phrase insertion and corrections.
3. While idle, run `whisrs-ibus enable`. Use the same microphone, model and
   paragraph. Observe provisional composing text, replacements and finalization.
4. Test Stop during a draft, then a separate explicit Cancel. Observe that final
   text remains after Stop and an uncommitted draft is discarded on Cancel.
5. While idle, run `whisrs-ibus disable` to restore the saved original profile.
   Run `enable` again if you prefer the companion afterwards.

Compare the recognition source fairly: keep microphone, model and network the
same. Original Lemonade server-VAD already supplies completed phrases during
pauses. Our added behavior is revision inside an unfinished composing region,
not the existence of realtime recognition itself. Model mistakes are separate
from whether provisional corrections are displayed.

If a custom deployment owns the recorder profile or adapter service, use its
profile-switching commands instead of layering this standalone manager onto it.
