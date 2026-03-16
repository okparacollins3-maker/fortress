**Week 1 Scope**
Week 1 is the memory-building phase for the mix brain. The target is not "full autonomous mixing" yet. The target is a clean inventory-backed knowledge base that tells the future decision engine:

- what each important Waves plugin is for
- which track roles it belongs on
- what spatial effect it tends to create
- what safe starting moves look like
- which plugins are still deferred because the host path is not complete

**Current Week 1 Assets**
- Core theory map: [waves_theory_map.json](/Users/dxxb/trap-machine/fortress/data/waves_theory_map.json)
- Role model: [mixing_roles.json](/Users/dxxb/trap-machine/fortress/data/mixing_roles.json)
- Rule model: [mixing_rules.json](/Users/dxxb/trap-machine/fortress/data/mixing_rules.json)
- Family templates for remaining plugins: [waves_family_templates.json](/Users/dxxb/trap-machine/fortress/data/waves_family_templates.json)
- Full inventory backlog: [waves_mapping_backlog.json](/Users/dxxb/trap-machine/fortress/data/waves_mapping_backlog.json)
- Measurable feature layer: [feature_extractor.py](/Users/dxxb/trap-machine/fortress/src/mix/feature_extractor.py)
- Mix-state schema: [mix_state.py](/Users/dxxb/trap-machine/fortress/src/mix/mix_state.py)
- Backlog builder: [build_waves_week1_backlog.py](/Users/dxxb/trap-machine/fortress/tools/build_waves_week1_backlog.py)
- Completion audit: [audit_week1_mix_memory.py](/Users/dxxb/trap-machine/fortress/tools/audit_week1_mix_memory.py)

**Backlog Counts**
From [waves_mapping_backlog.json](/Users/dxxb/trap-machine/fortress/data/waves_mapping_backlog.json):

- `259` total Waves entries
- `60` already mapped at high resolution
- `205` standard FX still pending theory expansion
- `13` instruments pending dedicated sound-design metadata
- `11` surround or multichannel plugins pending host-aware mapping
- `3` immersive plugins pending Atmos-capable host exposure
- `7` skip items
  - `4` blocked components
  - `3` wrappers or non-runtime targets

**Mapping Tiers**
**Tier 1: Core mapped now**
These are the first decision-engine plugins already captured in depth:

- `F6`
- `CLA-76`
- `CLA-2A`
- `API-2500`
- `H-Reverb`
- `Abbey Road Chambers`
- `S1`
- `J37`
- `L2`
- `WLM`
- `InPhase`
- `Vitamin`
- `SSL EV2 Channel`
- `REQ`
- `RComp`
- `MV2`
- `RVox`
- `H-Delay`
- `Abbey Road Saturator`
- `Scheps Omni Channel`
- `API-550`
- `API-560`
- `Abbey Road RS124`
- `Abbey Road Vinyl`
- `AudioTrack`
- `BB Tubes`
- `C1`
- `C4`
- `C6`
- `CLA Bass`
- `CLA Drums`
- `CLA MixHub`
- `CLA Vocals`
- `Clarity Vx`
- `Clarity Vx DeReverb`
- `DeEsser`
- `dbx-160`
- `H-Comp`
- `H-EQ`
- `IR-L`
- `JJP-Vocals`
- `KramerTape`
- `L1`
- `L3-16`
- `LinEQ`
- `LinMB`
- `MaxxBass`
- `MaxxVolume`
- `PuigChild`
- `PuigTec`
- `Q10`
- `RBass`
- `RChannel`
- `RDeEsser`
- `RVerb`
- `Sibilance`
- `Smack Attack`
- `SSL E-Channel`
- `SSLComp`
- `Vocal Rider`

**Tier 2: Standard FX expansion**
These are the next `205` standard FX. They should be mapped by family first, then refined plugin-by-plugin.

Family-first pass order:
1. dynamics
2. EQ and cleanup
3. space and time
4. channel strips
5. saturation and color
6. imaging and meter tools

**Tier 3: Instruments**
These get mapped after instrument sweep confirms practical host behavior:

- `Bass Fingers`
- `Bass Slapper`
- `CODEX`
- `COSMOS`
- `CR8 Sampler`
- `Clavinet`
- `Electric Grand 80`
- `Electric200`
- `Electric88`
- `Element2`
- `Flow Motion`
- `GrandRhapsody`
- `StudioVerse Instruments`

**Tier 4: Surround / Multichannel**
These should only be theory-mapped after the multichannel host path is confirmed:

- `B360`
- `C360`
- `DTS Neural DownMix`
- `DTS Neural UpMix`
- `Dorrough Surround 5.0`
- `Dorrough Surround 5.1`
- `L360`
- `MV360`
- `R360`
- `S360`
- `UM`

**Tier 5: Immersive**
These require a real Atmos-capable project path:

- `Immersive Wrapper`
- `Spherix Immersive Compressor`
- `Spherix Immersive Limiter`

**Tier 6: Skip**
Do not feed these into the decision engine as usable mix choices:

Blocked:
- `Clarix LB`
- `Dugan Speech`
- `Feedback Hunter`
- `Primary Source Expander`

Wrappers / non-runtime targets:
- `WaveShell1-VST3 16.7`
- `WaveShell1-VST3-ARA 16.7`
- `Waves StudioRack for OBS`

**Week 1 Execution Order**
1. Lock schema stability.
   - Keep `waves_theory_map.json`, `mixing_roles.json`, and `mixing_rules.json` stable enough for code to consume.
2. Expand Tier 2 by family, not by random plugin order.
   - Add 10-20 plugins per family block.
   - Reuse the same fields as the core map.
3. Keep aliases canonical.
   - The `plugin` field must match runtime inventory names.
   - Human-readable names belong in `aliases` when needed, like `RVox` -> `Renaissance Vox`.
4. Do not mark host-constrained plugins as ready.
   - Instruments, surround, and immersive plugins can be planned now, but should not be marked "mapped for runtime decisions" until their host path is stable.
5. Keep theory entries practical.
   - `mix_goals` should be action-oriented.
   - `safe_starting_moves` should be conservative.
   - `avoid_when` should prevent obvious misuse.

**How To Know Week 1 Is Actually Done**
Run these two commands:

```bash
cd ~/trap-machine/fortress
python3.11 tools/build_waves_week1_backlog.py
python3.11 tools/audit_week1_mix_memory.py
```

Week 1 passes only if the audit returns:
- `"passed": true`
- `inventory_total == backlog_total`
- every plugin is covered by one of:
  - `explicit_plugin_map`
  - `family_template`
  - `intentional_exclusion`
- no explicit theory entry points at a non-existent inventory name
- explicit plugin map depth is at least `60`

That makes Week 1 measurable instead of subjective.

**Definition Of Done For Week 1**
Week 1 is complete when:

- the three core JSON files are stable and tested
- the extractor can produce reliable track and pairwise features
- every Waves plugin is present in the backlog with a clear tier and action
- the first theory map covers the core decision-engine set
- the next expansion order is unambiguous

That is the correct boundary. Week 1 creates memory and structure. Week 2 turns that structure into decisions.
