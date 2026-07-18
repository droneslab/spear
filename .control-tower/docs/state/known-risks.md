# Known Risks

- Tower role leakage into direct implementation if delegation discipline is not maintained.
- Memory drift if imported sessions are not curated into docs and working summaries.
- Session ambiguity if Tower sessions are not resumed through `tower resume`.
- The 2026-07-17 local Fab `shopping_mall_scene` cook generated staged/archive paks that include licensed Fab content. They are local-only evidence; do not publish/share active package files as clean public package evidence until a public recook is restored.
- The 2026-07-17 `shopping_mall_scene` runtime smoke is blocked, not passed, because existing UnrealEditor/SpearSim PID `1022526` answered RPC during startup. Rerun live smoke only after that process is closed.
- Case-insensitive scans still find reachable/tracked Control Tower run artifacts and deleted helper-script history with college/japanese-office references. These do not appear to be current licensed Unreal asset dirs, but they may fail a strict "no public references to licensed environments" cleanup standard.
- Transcript `019f6dfd` records external world storage at `~/Dataspace/infinigen-worlds/infinigen-worlds -> /mnt/share/local/eph/infinigen-worlds`, with local `.umap` symlinks and private licensed dirs outside tracked Git. Scout did not independently inspect that external path, so revalidate it before advising another developer to rely on it.
- Infinigen scenes are procedurally generated; each imported map still needs visual inspection for scale, collision, lighting, and player start placement before data collection.
- `one_bed_apartment` has complete flythrough MP4s for visual review, but this does not validate interactive collision, scale, lighting, or player-start quality.
- Dark cafeteria orbit validation passed empirically, but capture render-history/show-flag readback remains unverified in metadata and the editor report could not directly clear map build data; keep luma/frame validation checks visible when applying the workflow to future maps.
- `examples/flashlight/README.md` has previously drifted outside the durable docs harness for some Scribe packets. Keep `docs/` and checked launcher/config files canonical unless a task explicitly includes examples docs.
- Realistic live cafeteria flashlight runtime validation remains unproved until run from a display-capable Vulkan/NVIDIA session. Do not imply visual behavior or hardware RT readback has passed until a live run logs the expected VULKAN_SM6/ray-tracing signatures.
- Active Linux paks can become stale after package overwrites even when durable docs say a map was previously cooked. For future `MapNotFound` reports on documented maps, verify active archive and staged pak listings before debugging launcher aliases or map names.
