# Agent notes: payroll-agent

## Feature map
- Read `FEATURE_MAP.md` first: it says which file and function owns each feature, with a "Where to change X" table. Search only when the map has no answer, then add that answer to the map.
- When a change adds, moves, renames or removes a feature, file, entry point or tunable constant, update its block in `FEATURE_MAP.md` in the same commit.
- Before committing, run `python scripts/check_feature_map.py`. It must print 0 broken; add any UNMAPPED file it lists to a feature block.
- Read the whole block, not one line: a feature's `consts`, `flow` and `gotchas` (and any block it links) list the values, readers and second copies you must change too.
- After changing a tunable value, search the repo for the old value (code, tests, docs, UI text) and update every copy, even ones the map missed; then add any missed copy to the map.
- After changing a constant or setting, run `python scripts/gen_tunables.py`, update every reader, copy and test `TUNABLES.md` lists for it, and commit `TUNABLES.md`.
