# Illustrated UI verification — 8 December 2026

- Frontend build: `npm --prefix frontend run build` succeeded using the repository's existing TypeScript stripping build. No separate TypeScript type checker was installed or run.
- Application: inspected the existing running application at `http://127.0.0.1:8000`, with WebSocket connected and five agents online. A separate sandboxed launch could not bind the XMPP port; the existing application was reused.
- One existing cooperative MAS replay: `Exp_1156_pb_ADAPT-Lite`, run from the UI at maximum speed, completed at 240.3 seconds. The conclusion was `AC483.ResistanceOffset`, support 1.00, `DIAGNOSIS_SUPPORTED`. This matches the scenario's existing fault injection. The AC load and its incoming connection showed the supported-fault colour; other equipment retained its reported state.
- Browser inspection: 14 component cards, 11 sensor cards, 13 original electrical connections; zero intersecting component card bounds, zero vertically clipped cards, and all 25 image placements loaded. Desktop verification used a temporary 1440 × 1000 viewport; the narrow default viewport uses contained horizontal schematic scrolling.
- Evidence inspector: selecting AC483 showed its name, ID, owner, current reading and live supporting evidence.
- Screenshot: `illustrated-fault-demo.jpg`, genuine full-page browser capture, with AC483 selected.
- No benchmark suite, E1–E8 experiments, or experimental report regeneration was run. Backend, topology, datasets and diagnostic rules were not edited.

The 12 local WebP assets and their generation prompts are documented in `frontend/assets/equipment/README.md`.
