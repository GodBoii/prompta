# Prompting knowledge

- [Research](research/) contains the papers and the technique map.
- [Techniques](techniques/) contains the catalog, source metadata and excerpts. Regenerate them with the [maintenance scripts](../scripts/maintenance/) from the repository root.
- [Providers](providers/) contains official rules and dated source snapshots for Claude, ChatGPT, Gemini, Grok and Hermes. In each folder, `rules.json` holds the rules and the date they were checked, and `sources.json` holds the URLs and SHA-256 hashes. The `refresh_sources.py` scripts download the guides again, but they do not update the rules: reread the changed pages first.
- [Open models](open-models/) groups pinned model cards by publisher or family. The manifest maps stable model IDs to relative file paths and checksums.
- [Skills](skills/) contains skill rules, templates and reference materials.
