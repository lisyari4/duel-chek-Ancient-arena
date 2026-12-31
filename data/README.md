# Local data layout

- `source_db/` — structured Ancient Arena records imported from the user-supplied
  source archive (build `1a5b3bb`). This archive's Workshop identity is not confirmed
  to match the current Season 4 live Workshop item; the app displays this warning.
- `icon_library/` — bundled PNG references from the source archive and earlier Dota
  icon collection. First launch adds `wiki_abilities/` and `wiki_items/` from the
  official Ancient Arena Wiki.
- `wiki_catalog/` — downloaded official Wiki item/ability names, categories, prices,
  page text, and ability statistics. Created by `update_ancientarena_wiki.py`.
- `dota2_base/` — Dota 2 base abilities, items, heroes, and numeric ID maps downloaded
  from the public `odota/dotaconstants` build.
- `history_cache/` — cached public match-history pages and the extracted duel player
  dataset used by the local historical model.
- `duel_model.json` — created only after the history dataset passes validation gates.
  The app will not invent probabilities if this file is absent or not validated.
- `abilities.json` at this directory level is legacy prototype data; current live
  analysis uses `source_db/`, `dota2_base/`, and `wiki_catalog/`.

All collected history, model files, and screenshots stay on the local computer.
