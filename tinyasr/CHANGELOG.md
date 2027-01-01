# Changelog

## 0.7.0

- Update the locally patched TinyASR decoder to 82df8aa. Language packs are unchanged.
- Merge the 0.6.0 accuracy page and phrase corrections into TinyASR Context. Recordings remain off by default.
- Compare beam width, context strength and phrase limits in Czech or English. Apply a tested profile without restarting.
- Optional sentence hints from registered Assist voice triggers. No additional HA permissions.

## 0.6.0 (upstream)

- New `corrections` option: replace phrases that are often misheard with what you meant.
- New accuracy test page (**Open Web UI**) for administrators: listen to recent voice commands, see what was heard, add corrections without a restart, and compare beam widths on your own recordings. Recordings are only kept if you turn that on, and only in memory. The scoring is based on work by @asdf-qwert (#3).

## 0.5.0

- New permission: Home Assistant API access (admin level) for automatic context, enabled by default.
- Read area, floor and entity names and aliases locally every two minutes. Only Assist-exposed entities are considered by default. Separate switches control each source and manual hints.
- Prioritize manual hints. Choose 32, 64, 128 or 256 usable phrases. Cache the last graph per model and fall back to manual hints when HA is unavailable.

## 0.4.2 (TinyASR Context fork)

- Added optional context phrases and adjustable strength for file decoding with beam ≥ 2.
- Added Czech settings labels and a distinct discovery name for testing alongside upstream.

## 0.4.1

- When a client does not say which language it wants, the preloaded language is used if there is exactly one. Before, it was always Arabic. With the default options this means English instead of Arabic. Thanks to @asdf-qwert (#2).

## 0.4.0

- Experimental support for 64-bit ARM (`aarch64`), such as the Raspberry Pi 4 and 5 with a 64-bit system. Tested under emulation only, not yet on a real device.

## 0.3.0

First public release.

- Speech-to-text in 76 languages over the Wyoming protocol
- Automatic discovery by Home Assistant
- Models are downloaded on first use, or at startup with the `preload` option
- Arabic, Chinese, Japanese, Serbian and Uzbek variants
