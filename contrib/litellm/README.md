# Optional model-binding overlay for LiteLLM 1.113.4

This is an offline operator tool, separate from the desktop package. It builds
a reviewed overlay for Lemonade's top-level `session.model` policy. Read the
[gateway guide](../../docs/litellm.md) before applying it. The whisrs-ibus client
does not need to import or run this helper.

The input is LiteLLM's unmodified
`litellm/litellm_core_utils/realtime_streaming.py` from the exact reviewed
deployment. Its expected SHA-256 is:

```text
878502ae95c7874178dc88935b03f6bea9e20a09c25e78733742bd74c61870df
```

Obtain that source from your pinned installation or image using your normal
deployment tooling. Then, on local files:

```bash
python3 contrib/litellm/model_binding.py \
  --source /absolute/path/original/realtime_streaming.py \
  --output /absolute/path/overlay/realtime_streaming.py \
  --model whisper-v3-turbo-FLM
```

The model must equal the actual backend model configured for the speech alias.
The helper checks the full input checksum and exact code anchors. It writes
a separate owner-only file, leaves the input intact, refuses a different
existing output and rejects symlinks. Repeating the same build is idempotent.
It handles no API key, audio or transcript and performs no network request.

An operator can mount the generated file read-only over that module in their
own pinned gateway image, using the module's actual path and permissions for
the gateway's runtime user. For the reviewed image that path was
`/app/.venv/lib/python3.13/site-packages/litellm/litellm_core_utils/realtime_streaming.py`;
it is image-specific. This repository supplies no automatic deployment/restart
command. Preserve a rollback to the original image/configuration.

Before enabling clients, verify that a restricted speech key cannot change
the recognizer through top-level or nested fields, including when transcription
intent is omitted. Also verify normal conversation routing remains intact,
invalid/unrelated keys are refused, administrative routes are denied, and a
non-default flat VAD setting survives the gateway. The desktop `doctor` checks
catalog authorization only; it does not establish these policy properties.

If the checksum fails, review the new source/version and its tests. Do not
change the expected checksum just to make the helper accept unknown code.
The overlay is a workaround for the reviewed version, not a claim that every
LiteLLM release has the same behavior.
