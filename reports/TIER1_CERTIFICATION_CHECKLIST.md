# Tier-1 Certification Checklist

This checklist tracks whether Tier-1 plugins are research-ready, book-anchored, trusted, controllable, live-sweep validated, ear-verified, and complete.

## Summary

- Total plugins: `50`
- Research ready: `50/50`
- Book anchor present: `50/50`
- Book anchor exact: `1/50`
- Manual trusted: `44/50`
- Installed: `50/50`
- Inventory controllable: `50/50`
- Parameter scan success: `50/50`
- Control map match: `50/50`
- Live sweep seen: `50/50`
- Live sweep passed (conservative): `48/50`
- Ear verified: `1/50`
- Complete: `1/50`

## Meanings

- `research_ready`: manual + Gibson + Owsinski + source-count gates are satisfied.
- `book_anchor_present`: the plugin entry includes a real book anchor, even if it is contextual.
- `book_anchor_exact`: the plugin entry includes exact page-based book citation material.
- `manual_trusted`: the plugin is present in the trusted-manual autonomy dataset.
- `inventory_controllable`: the runtime inventory exposes a controllable component and parameter path.
- `live_sweep_passed_conservative`: the historical live sweep shows a complete pass with no plugin-level failures under a conservative read of the artifact.
- `ear_verified`: the plugin has been heard in Logic and matched against the theory.
- `complete`: all required gates are closed, including ear verification.

## Checklist

| Plugin | Source | Research | Book | Book Exact | Trusted | Installed | Controllable | Param Scan | Control Match | Live Seen | Live Pass | Ear | Complete |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Abbey Road Chambers | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| Abbey Road RS124 | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · | · |
| Abbey Road Saturator | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · | · |
| API-2500 | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| API-550 | explicit_map | ✓ | ✓ | · | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| API-560 | explicit_map | ✓ | ✓ | · | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| AudioTrack | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| C1 | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| C4 | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| C6 | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| CLA MixHub | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| CLA Vocals | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| CLA-2A | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| CLA-76 | manual_dossier | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Clarity Vx | explicit_map | ✓ | ✓ | · | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| dbx-160 | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| DeEsser | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| F6 | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| H-Comp | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| H-Delay | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| H-EQ | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| H-Reverb | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| InPhase | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| IR-L | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| J37 | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| KramerTape | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| L1 | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| L2 | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| L3-16 | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| LinEQ | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| LinMB | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| MaxxBass | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| MV2 | explicit_map | ✓ | ✓ | · | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| RBass | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| RChannel | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| RComp | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| RDeEsser | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| REQ | explicit_map | ✓ | ✓ | · | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| RVerb | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| RVox | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| S1 | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| Scheps Omni Channel | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| Sibilance | explicit_map | ✓ | ✓ | · | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| Smack Attack | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| SSL E-Channel | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| SSL EV2 Channel | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| SSLComp | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| Vitamin | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| Vocal Rider | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |
| WLM | explicit_map | ✓ | ✓ | · | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | · | · |

## Gaps

Trust gap plugins:

- `API-550`
- `API-560`
- `Clarity Vx`
- `MV2`
- `REQ`
- `Sibilance`

Live-sweep gap plugins:

- `Abbey Road RS124`
- `Abbey Road Saturator`

Ear-verification gap plugins:

- `Abbey Road Chambers`
- `Abbey Road RS124`
- `Abbey Road Saturator`
- `API-2500`
- `API-550`
- `API-560`
- `AudioTrack`
- `C1`
- `C4`
- `C6`
- `CLA MixHub`
- `CLA Vocals`
- `CLA-2A`
- `Clarity Vx`
- `dbx-160`
- `DeEsser`
- `F6`
- `H-Comp`
- `H-Delay`
- `H-EQ`
- `H-Reverb`
- `InPhase`
- `IR-L`
- `J37`
- `KramerTape`
- `L1`
- `L2`
- `L3-16`
- `LinEQ`
- `LinMB`
- `MaxxBass`
- `MV2`
- `RBass`
- `RChannel`
- `RComp`
- `RDeEsser`
- `REQ`
- `RVerb`
- `RVox`
- `S1`
- `Scheps Omni Channel`
- `Sibilance`
- `Smack Attack`
- `SSL E-Channel`
- `SSL EV2 Channel`
- `SSLComp`
- `Vitamin`
- `Vocal Rider`
- `WLM`
