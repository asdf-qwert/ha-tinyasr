# TinyASR Context

## Setup

1. Start the app.
2. Open **Settings → Devices & services** and add the discovered **TinyASR Context** device.
3. Open **Settings → Voice assistants**, choose an assistant and set **Speech-to-text** to **TinyASR Context**.

If nothing is discovered, add the **Wyoming Protocol** integration by hand. The host is the **Hostname** shown on the app's information page and the port is `10320`.

## Options

Restart the app after changing an option.

| Option | Default | Meaning |
|---|---|---|
| `preload` | `en` | Languages downloaded and loaded when the app starts, so the first command is fast. |
| `threads` | `3` | CPU threads used while recognizing (1–4). |
| `beam` | `4` | How many alternatives are compared (1–8). `1` is fastest; higher can be slightly more accurate. |
| `corrections` | none | Phrases that are often misheard, and what to use instead. See [Corrections](#corrections). |
| `keep_recordings` | `false` | Keep the last 20 voice commands in memory for the [accuracy test](#accuracy-test). |
| `log_text` | `false` | Write the recognized text to the app log. Turn this on only while testing, because the log then contains what was said. |
| `context_phrases` | `[]` | Short manual hints shared by all clients and languages. Empty disables manual hints only. |
| `context_score` | `1.3` | Strength from 0 to 3. Zero disables context. Requires beam ≥ 2. |
| `auto_context` | `true` | Refresh vocabulary every two minutes. Turn off to use only manual hints. |
| `context_limit` | `"64"` | Select 32, 64, 128 or 256 usable phrases including the manual extraction. |
| `area_names`, `area_aliases` | `true` | Include room names and alternative forms independently. |
| `floor_names`, `floor_aliases` | `true` | Include floor names and alternative forms independently. |
| `entity_names`, `entity_aliases` | `true` | Include friendly names and aliases of supported entities. |
| `sentence_hints` | `false` | Sample registered sentence triggers when automatic context is on. |
| `exposed_only` | `true` | Restrict entities to those exposed to Assist. Areas and floors are independent. |
| `manual_context` | `true` | Keep manual hints first. Disable to ignore the list without deleting it. |

### Automatic context

The app uses Supervisor for local [Home Assistant API access](https://developers.home-assistant.io/docs/apps/communication/). This grants admin-level permissions. The app reads registry metadata, Assist exposure and friendly names. It does not change HA entities or control devices. The administrator page can save this app’s own options through Supervisor. Turning off automatic context stops these queries but does not revoke the permission. Keep the Wyoming port internal.

No separate password, cloud account or automation is required. After model download, vocabulary refresh and recognition work over the local system. Names stay in process memory. The app logs counts without printing the list. Transcripts can include names, so keep transcript logging disabled.

After an HA rename or exposure change, allow two minutes for refresh. New requests use the updated list. A failed refresh drops automatic hints and retries, starting after 15 seconds. Manual hints still work. Changes to the app options themselves require an app restart.

The app ignores hidden, disabled, diagnostic and configuration entries, unsupported domains and technical labels. It prioritizes short nicknames and distinctive device terms, then balances sources to avoid filling the list with variants of one name. Czech recognition also gets a few common verb combinations for eligible devices. The first 768 ranked candidates are available to the decoder. It skips duplicates and phrases it cannot encode in 2–12 model tokens. The selected limit is a ceiling. Recognition hints never grant permission to operate an entity.

### Sentence hints

With this option on, the app requests [registered trigger sentences](https://github.com/home-assistant/core/blob/2026.12.4/homeassistant/components/conversation/http.py) via `conversation/sentences/list` during each refresh. This requires the existing admin permission. It does not retrieve automation actions, read YAML files or change which commands Assist accepts. The entity exposure filter applies only to entity metadata. Trigger text can contain private names, codes and workarounds for recognition errors. Leave this option off if those should stay out of recognition hints.

For example, `(start|activate) [the] movie mode` can suggest “start movie mode” and “start the movie mode”. The sampler takes the first alternative and keeps or drops optional words as a group. It also considers the second word in a leading group if it appears in that position in multiple distinct groups. It can keep a short prefix before a slot, without guessing values. It skips complex patterns such as permutations. Standalone misspellings can still be selected. The sampler reads up to 2,048 templates of up to 1,024 characters each and offers up to one quarter of the phrase limit. Manual hints still take priority. Languages share these suggestions. Test recognition with your own microphone, including unrelated commands.

### Evaluation

For 0.7.0 we replayed 256 synthetic Czech clips with two threads and beam 5. This extends the earlier set below by 48 samples, including negative controls. The results are normalized exact transcripts before any corrections, using the same scoring convention as below. The vocabulary and test cases were tuned together, so these numbers are exploratory. They are not a prediction for another home or microphone.

| Decoder | Sentence hints | Strength | Limit | Exact | Word edits |
|---|---|---:|---:|---:|---:|
| 39021c5 | off | 1.3 | 64 | 216 | 58 |
| 39021c5 | on | 1.3 | 64 | 221 | 53 |
| 82df8aa | on | 1.3 | 64 | 221 | 53 |
| 39021c5 | on | 1.6 | 64 | 228 | 44 |
| 82df8aa | on | 1.6 | 64 | 228 | 44 |
| 82df8aa | on | 1.6 | 128 | 225 | 47 |
| 82df8aa | on | 1.8 | 64 | 224 | 49 |
| 82df8aa | on | 2.0 | 64 | 223 | 49 |

The updated decoder tied the old one at the same settings. The improvement in these examples comes from the vocabulary and strength. Check ordinary commands and unrelated speech before adopting a higher strength.

#### Earlier limit comparison

One exploratory Czech test used 144 synthetic home commands, 40 additional synthetic examples focused on names and devices, and 24 control recordings. Beam 5, two threads, score 1.3, same manual hints and input files. Scoring ignores case and punctuation and equates numeric and spoken Czech forms of 0, 50 and 100 percent.

| Mode | Main | Names and devices | Controls |
|---|---:|---:|---:|
| Manual only | 116/144 | 31/40 | 21/24 |
| 32 | 116/144 | 32/40 | 21/24 |
| 64 | 119/144 | 34/40 | 21/24 |
| 128 | 119/144 | 34/40 | 21/24 |
| 256 | 119/144 | 34/40 | 21/24 |

64 was the smallest limit tied for best on this sample. Actual results depend on names, microphones and speakers. Compare a few of your own ordinary requests before increasing the limit.

### Try context hints

For Czech, try these options and restart the app. Each phrase is a hint to the decoder. Assist still needs to understand the resulting text.

```yaml
preload: [cs]
threads: 2
beam: 5
log_text: false
context_phrases:
  - otevři lamely
  - zavři lamely
context_score: 1.3
```

Use up to 32 short entries and 2048 UTF-8 bytes including separators. The app combines the entries into a title for TinyASR's file context API. The decoder may filter common words. Excessive bias can change unrelated commands. Compare a few ordinary requests with and without hints. Set the score to 0 and restart to disable hints while retaining the list. Invalid lists fall back to ordinary recognition with a warning.

Phrases are stored in the app configuration and can appear in backups. Avoid sensitive data. The app logs the active score and beam without listing phrases. Keep `log_text` off to avoid logging transcripts.

Languages that are not preloaded still work. The first time one is used, its model (about 35 MB) is downloaded, which takes a second or two on a fast connection.

If a client does not say which language it wants, the preloaded language is used when there is exactly one, and Arabic otherwise. Home Assistant normally sends the language set in the assistant.

Loaded models stay in memory until the app restarts, using about 50 MB or more each. Downloaded models are stored in the app's data folder and left out of backups.

## Corrections

If the same command keeps being misheard, add the wrong text and the right one:

```yaml
corrections:
  - heard: turn on the lamb
    meant: turn on the lamp
```

You can also add corrections on the [accuracy test](#accuracy-test) page, which shows what was heard.

- Use the whole phrase rather than one word where you can. A correction applies everywhere, so changing `lamb` alone would also change a request for a lamb recipe.
- Only whole words are replaced: `lamp` does not change `lamps`. In languages written without spaces, such as Chinese, Japanese and Thai, the text is replaced wherever it appears.
- Capital letters and punctuation in `heard` are ignored.
- If several corrections fit, the longest is used.

## Accuracy test

Select **Open Web UI** on the app's page. Only administrators can open it.

1. Turn on **Keep recent recordings** and speak your usual commands to your voice assistants.
2. For each recording, select **It's right**, or type what you said.
3. If a command was misheard, select **Add correction**. It works immediately.
4. Choose **Beam width**, **Context strength** or **Phrase limit**. Select **Compare** to vary only that setting. Each test includes a warm-up. It uses the raw transcript before corrections, without sending it to Assist or executing commands.
5. The results show exact matches, word edits relative to the reference word count, median latency and the slowest run. Word scoring ignores case and punctuation. Fewer edits win, then more exact matches. Choose **Use** to save the settings in Supervisor and apply them to subsequent requests. Tests do not change the live settings by themselves.

The language menu switches between English and Čeština. Use a beam of at least 2 for context. Strength 0 bypasses hints. To compare phrase limits, enable automatic context with a nonzero strength. A larger limit may not change results if too few phrases can be encoded.

Corrections are persistent, apply to all clients and can appear in backups. Do not put secrets in them. Automatic hints, reference text and recordings are kept in process memory. Switching off recordings also clears reference text. The optional transcript log is independent.

The app keeps the last 20 commands of up to 30 seconds each, from everyone who uses your voice assistants. They stay in memory and are erased when you turn this off or the app restarts. Administrators can listen to them until then, so turn it off when you are done.

Timings cover recognition only. Live requests can delay individual runs. A few recordings are enough to find misheard commands, but not to prove that one beam width is better than another.

## Languages

| Language | Code | Language | Code | Language | Code |
|---|---|---|---|---|---|
| Afrikaans | `af` | Greek | `el` | Odia | `or` |
| Albanian | `sq` | Gujarati | `gu` | Persian | `fa` |
| Amharic | `am` | Hebrew | `he` | Polish | `pl` |
| Arabic | `ar` | Hindi | `hi` | Portuguese | `pt` |
| Armenian | `hy` | Hungarian | `hu` | Punjabi | `pa` |
| Assamese | `as` | Icelandic | `is` | Romanian | `ro` |
| Azerbaijani | `az` | Indonesian | `id` | Russian | `ru` |
| Bashkir | `ba` | Italian | `it` | Serbian | `sr` |
| Belarusian | `be` | Japanese | `ja` | Sinhala | `si` |
| Bengali | `bn` | Kannada | `kn` | Slovak | `sk` |
| Bosnian | `bs` | Kazakh | `kk` | Slovenian | `sl` |
| Bulgarian | `bg` | Khmer | `km` | Spanish | `es` |
| Burmese | `my` | Korean | `ko` | Swedish | `sv` |
| Cantonese | `yue` | Kurdish (Kurmanji) | `ku` | Tajik | `tg` |
| Chinese (Simplified) | `zh-Hans` | Kurdish (Sorani) | `ckb` | Tamil | `ta` |
| Chinese (Traditional) | `zh-Hant` | Kyrgyz | `ky` | Tatar | `tt` |
| Croatian | `hr` | Lao | `lo` | Telugu | `te` |
| Czech | `cs` | Latvian | `lv` | Thai | `th` |
| Danish | `da` | Lithuanian | `lt` | Turkish | `tr` |
| Dutch | `nl` | Macedonian | `mk` | Turkmen | `tk` |
| English | `en` | Malay | `ms` | Ukrainian | `uk` |
| Estonian | `et` | Malayalam | `ml` | Urdu | `ur` |
| Finnish | `fi` | Marathi | `mr` | Uzbek | `uz` |
| French | `fr` | Mongolian | `mn` | Vietnamese | `vi` |
| Georgian | `ka` | Norwegian Bokmål | `nb` |  |  |
| German | `de` | Norwegian Nynorsk | `nn` |  |  |

These languages share a model, so loading one loads the others:

- Afrikaans, Danish, Dutch, Icelandic, Norwegian Bokmål, Norwegian Nynorsk, Swedish
- Albanian, Romanian
- Armenian, Georgian
- Assamese, Gujarati, Odia, Punjabi, Sinhala
- Azerbaijani, Turkish
- Bashkir, Tatar
- Bosnian, Bulgarian, Croatian, Macedonian, Serbian, Slovenian
- Chinese (Simplified), Chinese (Traditional)
- Czech, Polish, Slovak
- English, Russian, Ukrainian
- Estonian, Finnish, Hungarian
- French, German
- Hindi, Marathi, Urdu
- Indonesian, Malay
- Italian, Portuguese, Spanish
- Kannada, Malayalam, Tamil, Telugu
- Kazakh, Kyrgyz
- Kurdish (Kurmanji), Kurdish (Sorani)
- Lao, Thai
- Latvian, Lithuanian

### Variants

- **Arabic:** the region selects a dialect setting. Jordan, Lebanon, Palestine and Syria use Levantine; the Gulf states use Gulf Arabic; Algeria, Egypt, Iraq, Libya, Mauritania, Morocco, Sudan, Tunisia and Yemen each have their own. Plain `ar` is general Arabic.
- **Chinese:** Simplified (`zh-Hans`, `zh-CN`) or Traditional (`zh-Hant`, `zh-TW`) characters.
- **Japanese:** `ja`, or only hiragana (`ja-Hira`) or katakana (`ja-Kana`).
- **Serbian:** `sr` or `sr-Latn`.
- **Uzbek:** `uz` (Latin) or `uz-Cyrl`.

A region without its own setting uses the plain language, so `de-AT` works as `de`.

## Using it from another machine

The Wyoming port is not published by default. To use the app from outside Home Assistant, set a host port for `10320/tcp` in the app's network settings. The protocol has no password, so do this only on a network you trust.

## Troubleshooting

- **A language is missing in Home Assistant after an update:** reload the TinyASR entry under **Settings → Devices & services → Wyoming Protocol**.
- **"Recognition failed" in the log:** the model could not be downloaded or loaded. Check the internet connection and the lines above it; the app tries again on the next request.
- **The first command in a language is slow:** add that language to `preload`.
- **The text is wrong:** turn on `log_text`, repeat the command and compare. Also check that the assistant is set to the language you speak.
