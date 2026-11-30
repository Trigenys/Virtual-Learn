# Engineering principles — Virtual Learn

Status: working proposal approved by one cofounder; joint ratification required for changes to D-023/D-024/D-015. Existing decisions remain authoritative. No final runtime, UI aesthetic or new schedule is imposed.

## Product invariants
- Unified immersive experience: UI, instruments, environment and interactions must form one coherent product; UX/UI design remains with its designated owner. Scientific implementation and 3D assets have their own responsibility; integration and acceptance are shared.
- Scientific accuracy, offline-first, reusable architecture, data-driven experiment packs, resource-aware engineering and RAIDER (reusable, agnostic, idempotent, durable, engineering-grade, retroactive).
- No personal pupil data or internal commercial information in public GitHub; no external service dependency for TP execution.

## Modularity
Prefer a modular monorepo subject to POC findings (asset volume, Unity/JS toolchains and build cost). Separate prototypes until engine decision. Independent module tests, explicit dependency direction, narrow versioned contracts, no cyclic dependencies. Domain cannot import renderer, UI, storage or network. Use ports/adapters at meaningful boundaries; prefer composition and simple functions over speculative abstractions. A modular monolith is a candidate, not a requirement for one process across LAN.

## Pattern catalogue
- Factory / registry: construct instruments, materials, experiments and render adapters from validated data. Stable component IDs, schema versions and explicit unsupported-type errors. Abstract Factory only when coherent families require it.
- Strategy: interchangeable scientific solvers and evaluation rules, with shared reference fixtures.
- Adapter: isolate engine, LAN, storage and distribution. Do not force common executable code across C# and TypeScript prototypes.
- State / Command: explicit lifecycle and validated manipulation actions; no implicit state changes in the renderer.
- Observer/domain events: bounded, typed events; no frame-by-frame network broadcasts.
- Repository: persistence behind narrow domain interfaces.
- Composite: instruments and experiment configurations assembled from reusable capabilities.
- Object pool, Flyweight, cache and dirty flags only when profiling demonstrates benefit; bounded pools with disposal and ownership.
- New TP using known capabilities should require configuration and assets rather than copying scientific code. New physical laws require reviewed implementations and tests.

## Developer workflow
Independent branches/worktrees, small PRs, shared contracts and test fixtures, human review of agent output. Scoped tests and incremental builds, cached dependencies with limits, no idle containers or duplicate watchers; avoid simultaneous heavy editor/build/bake tasks on constrained machines. Profile CPU/GPU/RAM/disk and clean generated caches safely. Impact-aware CI with dependency propagation and full regression on release/unknown paths. No unrelated changes. Asset binaries versioned using appropriate storage only after cost/licensing review; no private data in GitHub. Update CLAUDE.md module guidance when stack is selected.

## Quality gates
Scientific tests and contract tests; deterministic measurements independent of rendering quality/frame rate; offline end-to-end test; target machine benchmark; release and repeated-session stability; review by both cofounders where applicable. No new experiment implementation before validated scientific fiche. Document evidence and limitations, not merely green jobs.
