**Goal**
Move from a mixed system of curated seed entries plus family templates to an explicit per-plugin theory map for all `252` real Waves runtime plugins.

**What Exists**
- Seed map: [waves_theory_map.json](/Users/dxxb/trap-machine/fortress/data/waves_theory_map.json)
- Family templates: [waves_family_templates.json](/Users/dxxb/trap-machine/fortress/data/waves_family_templates.json)
- Inventory backlog: [waves_mapping_backlog.json](/Users/dxxb/trap-machine/fortress/data/waves_mapping_backlog.json)
- Explicit generated map: [waves_explicit_theory_map.json](/Users/dxxb/trap-machine/fortress/data/waves_explicit_theory_map.json)

**What The Explicit Map Means**
Every real runtime plugin gets its own explicit entry with:
- category
- subcategory
- manufacturer family
- character
- Gibson 3D attributes
- frequency behavior
- Owsinski-style applications
- decision logic
- technical runtime notes
- validation status

This is explicit coverage, not the same thing as finished research.

**Validation States**
- `curated_seed`
  - manually written higher-confidence seed entries
- `generated_candidate`
  - plugin-specific entries generated from family templates and current local knowledge

Neither state should be treated as `verified_by_ear` until manual listening or documentation review is complete.

**How To Rebuild**
```bash
cd ~/trap-machine/fortress
python3.11 tools/build_waves_week1_backlog.py
python3.11 tools/generate_explicit_waves_theory_map.py
python3.11 tools/audit_explicit_waves_theory_map.py
python3.11 tools/build_deep_research_program.py
python3.11 tools/audit_deep_research_completion.py
```

**How To Know It Is Complete**
The explicit map layer passes only if:
- `explicit_entry_count == 252`
- every explicit entry maps to a real runtime plugin
- every real runtime plugin is present
- each entry has the required fields

**How To Improve Quality**
The quality pass should happen in this order:
1. Convert `generated_candidate` entries for highest-value plugins into `curated_seed` quality.
2. Listen to the plugin in Logic and mark `verified_by_ear`.
3. Add official manual or measured technical details if available.
4. Only then treat the entry as production-grade knowledge.

**Research Program Files**
- Entry template: [THEORY_ENTRY_TEMPLATE.json](/Users/dxxb/trap-machine/fortress/research/THEORY_ENTRY_TEMPLATE.json)
- Research program: [waves_research_program.json](/Users/dxxb/trap-machine/fortress/research/waves_research_program.json)

**Important Boundary**
- [audit_explicit_waves_theory_map.py](/Users/dxxb/trap-machine/fortress/tools/audit_explicit_waves_theory_map.py) tells you whether all `252` real plugins have explicit entries.
- [audit_deep_research_completion.py](/Users/dxxb/trap-machine/fortress/tools/audit_deep_research_completion.py) tells you whether those entries are actually research-complete under the strict rules:
  - at least `2` authoritative sources
  - Gibson review done
  - Owsinski cross-check done
  - ear verification done
  - manual review done

That distinction matters. Explicit coverage is not the same thing as completed research.

**Recommended Validation Order**
1. dynamics and vocal tools
2. EQ and cleanup
3. bus/master tools
4. reverb and delay
5. saturation and color
6. instruments
7. surround and immersive

**Current Correct Interpretation**
If the audit passes, you have explicit per-plugin coverage for all real runtime plugins.
That does not mean every line is fully researched to commercial-documentation level yet.
It means the system now has a plugin-specific memory surface for every runtime Waves plugin, and you can systematically upgrade the quality of each entry instead of filling gaps blindly.
