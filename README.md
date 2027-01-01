# TinyASR Context for Home Assistant

<img src="tinyasr/logo.png" alt="" width="96" align="right">

Local speech-to-text for [Home Assistant Assist](https://www.home-assistant.io/voice_control/) in 76 languages. It runs on the CPU, so there is no GPU to buy and no cloud service involved.

This app wraps [TinyASR](https://github.com/dkaraush/tinyasr), a small speech recognizer [published by Telegram](https://huggingface.co/TelegramMessenger/TinyASR), in a [Wyoming](https://www.home-assistant.io/integrations/wyoming/) server that Home Assistant discovers by itself.

- **Private:** audio is processed on your own machine. The internet is only used to download models.
- **Fast:** 8 seconds of Arabic speech take about half a second on an Intel N100.
- **Small:** about 35 MB to download and 50 MB of memory or more per model.
- **Readable output:** punctuation and capital letters included.

## Accuracy testing in 0.7.0

Open **Web UI** from the app in Home Assistant. The administrator page is available in English and Czech. Compare recognition settings on the same recordings and apply one result without a restart. Optional phrase corrections run before a transcript reaches Assist. Read [privacy and testing](tinyasr/DOCS.md#accuracy-test) before enabling recording. Recording is off by default.

## Automatic context hints

This fork of [al-faheem/ha-tinyasr](https://github.com/al-faheem/ha-tinyasr) prioritizes manual phrases and automatically refreshes names and aliases for areas, floors and Assist entities. It installs alongside the original app. See the [configuration and permissions](tinyasr/DOCS.md#automatic-context) before installing.

**Permission change in 0.5.0** — the app requests [Home Assistant API access](https://developers.home-assistant.io/docs/apps/communication/) through Supervisor. This grants admin-level access. The vocabulary reader requests metadata, friendly names through a fixed template and optionally registered sentences. It does not change exposure or execute commands. Disabling automatic context stops the queries but does not revoke the app permission.

Optionally include [voice commands from automations](tinyasr/DOCS.md#sentence-hints) in the vocabulary. This reads registered trigger sentences using the existing permission. It is off by default.

The engine patch in `tinyasr/context.patch` applies to the exact TinyASR revision pinned in the Dockerfile. It preserves the manual extraction path, counts encodable phrases, and caches one graph per loaded language pack. See [evaluation notes](tinyasr/DOCS.md#evaluation) for a comparison of the limits. The original measurements below are from upstream.

## Requirements

- A Home Assistant installation with apps (called add-ons in older versions), such as Home Assistant OS.
- A 64-bit Intel or AMD processor (`amd64`), or a 64-bit ARM processor (`aarch64`) such as the one in a Raspberry Pi 4 or 5. 32-bit systems are not supported.

**ARM support is experimental.** It gives correct results under emulation, but has not been tried on a real device, so its speed is unknown. If you run it on one, please [open an issue](https://github.com/asdf-qwert/ha-tinyasr/issues) and say how it went.

## Install

[![Add this repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fasdf-qwert%2Fha-tinyasr)

1. Use the button above, or add `https://github.com/asdf-qwert/ha-tinyasr` under **Settings → Apps → Install app → ⋮ → Repositories**.
2. Install **TinyASR Context** and start it. Your machine compiles the library during installation, so this can take several minutes, and probably longer on ARM boards.
3. Open **Settings → Devices & services**. TinyASR appears there as discovered; select **Add**.
4. Open **Settings → Voice assistants**, choose an assistant, and set **Speech-to-text** to **TinyASR Context**.

Options, the full language list and troubleshooting are in the [documentation](tinyasr/DOCS.md).

## Speed and accuracy

Measured by sending recordings through Home Assistant on an Intel N100 with 3 threads:

| Language | Length of recording | Time to text |
|---|---|---|
| Arabic | 6–8 s | 0.3–0.5 s |
| English | 4–8 s | 0.2 s |
| Dutch | 5–8 s | 0.5–0.8 s |
| French, German, Turkish | 13–17 s | 0.7–0.9 s |

Word error rate on short read-aloud sentences from [FLEURS](https://huggingface.co/datasets/google/fleurs): 5.8% for Arabic (25 clips) and 7.7% for English (100 clips). These are small samples of clear speech. Expect more mistakes with background noise or a distant microphone. TinyASR publishes [benchmarks for its other languages](https://dkaraush.github.io/tinyasr/benchmark.html).

## Limitations

- Each assistant recognizes one language: the one set in its settings. The language is not detected automatically.
- Text appears after you stop speaking, not while you speak.
- Rare names are often misspelled.

## License and credits

Licensed under the [GNU GPL v3](LICENSE), like TinyASR itself.

- Recognizer and models: [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr) and [TelegramMessenger/TinyASR](https://huggingface.co/TelegramMessenger/TinyASR)
- Voice activity detection: [Silero VAD](https://github.com/snakers4/silero-vad)
- Protocol: [Wyoming](https://github.com/OHF-Voice/wyoming)

This is an unofficial project. It is not affiliated with Telegram or Home Assistant.
