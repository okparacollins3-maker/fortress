# Tier-1 Issues Handoff

Generated: 2026-03-15

## Objective

Finish Tier-1 so the 50 critical Waves plugins are not just research-tagged, but fully certified for real use in Logic Pro.

This means closing the gap between:
- written research and book cross-checks
- runtime controllability metadata
- live Logic execution proof
- ear-verified truth

## Executive State

Current Tier-1 status:
- Total Tier-1 plugins: `50`
- Research ready: `50/50`
- Book anchor present: `50/50`
- Exact page-level book anchor: `1/50`
- Manual trusted: `44/50`
- Installed: `50/50`
- Inventory controllable: `50/50`
- Parameter scan success: `50/50`
- Control map match: `50/50`
- Live sweep seen: `50/50`
- Live sweep passed (conservative): `48/50`
- Ear verified: `1/50`
- Complete: `1/50`

Bottom line:
- Tier-1 is structurally covered.
- Tier-1 is not yet fully certified.
- The biggest remaining gaps are trust promotion, exact book anchoring, live control proof for 2 plugins, and ear verification for 49 plugins.

## What Is Proven

These claims are already supported by artifacts:
- All 50 Tier-1 plugins have explicit research entries.
- All 50 Tier-1 plugins have manual-reviewed, Gibson-reviewed, Owsinski-cross-checked, and source-minimum coverage.
- All 50 Tier-1 plugins are installed and present in runtime inventory.
- All 50 Tier-1 plugins have successful parameter scans.
- All 50 Tier-1 plugins have control-map matches.
- The system can perform research-backed selection across the full Tier-1 set.
- One plugin is fully complete end to end: `CLA-76`.

## What Is Not Honest To Claim Yet

These are not finished and should not be overstated:
- Tier-1 is not fully controllable end to end.
- Tier-1 is not fully safe for blind autonomous execution.
- Tier-1 is not fully book-anchored at exact page/chapter citation level.
- Tier-1 is not ear-verified except for `CLA-76`.
- Tier-1 is not complete as a truth-loop system.

## Open Issues

### 1. Conservative Live Control Gap: 2 Plugins

These two Tier-1 plugins are research-ready and structurally controllable, but do not yet have a conservative live-sweep pass in the current certification checklist:
- `Abbey Road RS124`
- `Abbey Road Saturator`

Why this matters:
- These are high-value character tools.
- They should not remain in a partially proven state if Tier-1 is being positioned as fully controllable.

Required work:
- Re-run live insert/open/control certification for both.
- Capture whether the plugin can be:
  - inserted reliably
  - window-opened reliably
  - at least one parameter moved reliably
  - optionally read back or visually confirmed
- Update the certification source artifact so the conservative pass becomes explicit, not inferred.

### 2. Trusted-Manual Brain Gap: 6 Plugins

These Tier-1 plugins are research-ready but are not yet promoted into the trusted-manual brain dataset:
- `API-550`
- `API-560`
- `Clarity Vx`
- `MV2`
- `REQ`
- `Sibilance`

Why this matters:
- The autonomy layer uses trust tiers.
- Until these plugins are promoted, they remain effectively `review_first` even if their research rows look mature.

Required work:
- Either create manual dossier overrides, or
- upgrade the trust builder criteria if there is sufficient source-backed evidence already present.
- Avoid blind promotion. Promotion should still require explicit reasons.

### 3. Exact Book Anchoring Gap: 49 Plugins

Current exact page-level book anchor coverage:
- `1/50`

Only `CLA-76` currently has exact page-based book anchoring in the Tier-1 certification checklist.

Why this matters:
- Current `owsinski_cross_checked` status is useful, but it is contextual support, not plugin-specific book proof.
- If the project standard is "manuals + books with maximum accuracy," this gap is real.

Required work:
- Introduce or enforce a separate exact-citation gate across Tier-1, for example:
  - `book_anchor_exact`
  - `book_source_title`
  - `book_pages`
  - `book_reasoning_note`
- Do not collapse contextual cross-checks into exact citation status.

### 4. Ear Verification Gap: 49 Plugins

Current ear-verified Tier-1 coverage:
- `1/50`

Remaining ear gap:
- all Tier-1 plugins except `CLA-76`

Why this matters:
- Ear verification is the truth loop.
- Without it, the system can be research-strong and still sonically wrong in practice.

Required work:
- Run a structured Tier-1 ear-verification pass in Logic.
- Minimum standard per plugin:
  - load plugin in Logic
  - audition on a relevant source
  - compare perceived result against manual claim and theory entry
  - mark `verified_by_ear = true` only if theory matches sound

### 5. Certification Standard Is Still Split Across Datasets

Current truth is distributed across multiple artifacts:
- explicit theory map
- manual dossiers
- trusted-manual brain
- Waves runtime status
- parameter scans
- control map
- live sweep progress
- ear verification state

Why this matters:
- It is easy for one dataset to look complete while another still blocks the plugin.
- The user-facing checklist is accurate, but the architecture is still multi-source and fragile.

Required work:
- Keep the certification checklist as the top-level truth table.
- Consider making it the canonical Tier-1 gate board for automation decisions.

## Acceptance Criteria For “Tier-1 Fully Controllable”

A Tier-1 plugin should not be called fully controllable until it passes all of these:
- `research_ready = true`
- `book_anchor_present = true`
- `book_anchor_exact = true` if the standard requires exact book proof
- `manual_trusted = true`
- `installed = true`
- `inventory_controllable = true`
- `parameter_scan_success = true`
- `control_map_match = true`
- `live_sweep_seen = true`
- `live_sweep_passed_conservative = true`
- `ear_verified = true`
- `complete = true`

If exact book citation is treated as optional, make that explicit in the standard. Right now it is the biggest semantic ambiguity in the project.

## Recommended Work Order

1. Close the 2 live control gaps
- `Abbey Road RS124`
- `Abbey Road Saturator`

2. Close the 6 trust gaps
- `API-550`
- `API-560`
- `Clarity Vx`
- `MV2`
- `REQ`
- `Sibilance`

3. Decide the book-proof standard
- contextual cross-check only, or
- exact page/chapter citations required for Tier-1

4. Run Tier-1 ear verification queue
- highest-value first: bus, vocal, low-end, and front-stage tools

5. Rebuild certification checklist and trusted brain
- do not mark Tier-1 complete until the checklist reflects the closed loop

## High-Value Starting Queue For Ear Verification

Suggested order:
- `API-2500`
- `Abbey Road RS124`
- `Abbey Road Saturator`
- `F6`
- `Clarity Vx`
- `L3-16`
- `SSLComp`
- `RVox`
- `Sibilance`
- `Vitamin`

## Key Artifacts

Current certification and status files:
- `/Users/dxxb/trap-machine/fortress/reports/TIER1_CERTIFICATION_CHECKLIST.md`
- `/Users/dxxb/trap-machine/fortress/reports/TIER1_CERTIFICATION_CHECKLIST.json`
- `/Users/dxxb/trap-machine/fortress/reports/TIER1_CERTIFICATION_CHECKLIST.html`
- `/Users/dxxb/trap-machine/fortress/reports/TIER1_FULL_SCAN_REVIEW.md`
- `/Users/dxxb/trap-machine/fortress/reports/TIER1_FULL_SCAN_REVIEW.json`

Primary source-of-truth inputs:
- `/Users/dxxb/trap-machine/fortress/data/waves_explicit_theory_map.json`
- `/Users/dxxb/trap-machine/fortress/data/waves_manual_validated_dossiers.json`
- `/Users/dxxb/trap-machine/fortress/data/waves_manual_brain_trusted.json`
- `/Users/dxxb/trap-machine/fortress/runtime/waves/waves_all_plugins_status.json`
- `/Users/dxxb/trap-machine/fortress/data/waves_parameters.json`
- `/Users/dxxb/trap-machine/fortress/data/waves_control_map.json`
- `/Users/dxxb/trap-machine/fortress/runtime/waves/standard_fx_exhaustive.progress.jsonl`

Generators:
- `/Users/dxxb/trap-machine/fortress/tools/build_tier1_certification_checklist.py`
- `/Users/dxxb/trap-machine/fortress/tools/build_tier1_scan_review.py`

## Regeneration Commands

```bash
cd /Users/dxxb/trap-machine/fortress
python3.11 tools/build_tier1_certification_checklist.py
python3.11 tools/build_tier1_scan_review.py
```

## Practical Summary For The Senior Developer

The Tier-1 layer is no longer a research problem.
It is now a certification problem.

The data says:
- the plugin set is structurally understood
- the plugin set is structurally controllable
- the plugin set is not yet fully proven in live use
- the project standard around exact book proof still needs to be made explicit

The shortest path to a credible Tier-1 completion claim is:
- fix the 2 live gaps
- fix the 6 trust gaps
- decide the exact book-proof standard
- run the ear-verification queue
