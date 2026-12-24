<p>
<picture>
  <source media="(max-width: 640px) and (prefers-color-scheme: dark)" srcset="assets/profile-path-mobile-dark.svg">
  <source media="(max-width: 640px) and (prefers-color-scheme: light)" srcset="assets/profile-path-mobile-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/profile-path-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/profile-path-light.svg">
  <img alt="From patient care to software. I grew up in Honolulu and now call Seattle home. Career path, oldest first. Earlier: Behavior therapist and research assistant. 2021: Data analyst. 2022: Software engineer. 2023: Software engineering team lead. 2024 to present: Solution architect and engineering team lead." src="assets/profile-path-light.svg" width="840">
</picture>
</p>

I came to software through data analysis. Today I lead engineering teams supporting federal healthcare agencies, and I still write code alongside the developers I mentor. We build tools for searching documents, checking results against their sources and reviewing AI drafts.

**[greglum.com](https://greglum.com)** · [Journey](https://greglum.com/journey) · [LinkedIn](https://www.linkedin.com/in/gregorylum/)

## Open source

I contribute to open-source projects in data storage, developer tools, Mac and iOS apps, web interfaces and R. Every figure below comes from a merged pull request.

<p>
<picture>
  <source media="(max-width: 640px) and (prefers-color-scheme: dark)" srcset="assets/profile-results-mobile-dark.svg">
  <source media="(max-width: 640px) and (prefers-color-scheme: light)" srcset="assets/profile-results-mobile-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/profile-results-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/profile-results-light.svg">
  <img alt="Measured results from four flagship pull requests. Lance #12819, 24× faster: Deletion vectors now load in parallel during row takes (32 fragments, cold, 32-way I/O, 10 ms added per read). T3 Code #56325, 12× less data per update: Linked threads now stream only the new text (Bytes per streaming tick, local relay test). Lance #12939, 3× fewer statistics reads: Compound full-text queries share one statistics fetch (Index statistics reads for a 7-leaf query, counted in tests). Unity Catalog #2628, 0 credentials to recreate: Server encryption keys now rotate in place (Old keys stay readable and secrets re-encrypt at startup)." src="assets/profile-results-light.svg" width="840">
</picture>
</p>

<p>
<picture>
  <source media="(max-width: 640px) and (prefers-color-scheme: dark)" srcset="assets/profile-breadth-mobile-dark.svg">
  <source media="(max-width: 640px) and (prefers-color-scheme: light)" srcset="assets/profile-breadth-mobile-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/profile-breadth-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/profile-breadth-light.svg">
  <img alt="456 merged pull requests across 18 open-source projects with 232k combined stars. Largest: LanceDB 189, Lance 100, Unity Catalog 53, T3 Code 43, Snatch Cam 21, Tango 14, and 12 more." src="assets/profile-breadth-light.svg" width="840">
</picture>
</p>

A flagship pull request ships a new public API, CLI command or SDK capability, hardens security, delivers a measured speedup or I/O reduction, or fixes a reliability problem that spans several layers, with tests.

<details>
<summary><strong>Flagship highlights</strong></summary>

| Project | Pull request | What changed |
| --- | --- | --- |
| Unity Catalog | [#2628](https://github.com/unitycatalog/unitycatalog/pull/2628) | Rotates the server credential encryption key without recreating stored credentials. |
| Unity Catalog | [#2552](https://github.com/unitycatalog/unitycatalog/pull/2552) | Rejects mixed Spark table changes up front so a failing alter cannot leave a partial commit. |
| Lance | [#12939](https://github.com/lance-format/lance/pull/12939) | Batches BM25 statistics for compound full-text queries (27 to 9 index reads). |
| Lance | [#12819](https://github.com/lance-format/lance/pull/12819) | Loads deletion vectors concurrently during row takes (438 to 18.5 ms in the PR benchmark). |
| LanceDB | [#5865](https://github.com/lancedb/lancedb/pull/5865) | Adds a background loop reset and an async context manager to the Python AsyncConnection. |
| LanceDB | [#5868](https://github.com/lancedb/lancedb/pull/5868) | Adds write and read parameters to table creation and open in the Node.js SDK. |
| PyIceberg | [#4845](https://github.com/apache/iceberg-python/pull/4845) | Adds the pyiceberg expire-snapshots CLI command. |
| T3 Code | [#56325](https://github.com/pingdotgg/t3code/pull/56325) | Streams linked-thread updates as text deltas (2,057 to 168 bytes per tick). |
| T3 Code | [#54670](https://github.com/pingdotgg/t3code/pull/54670) | Keeps unread steering messages across Codex session restarts. |
| LanceDB | [#6197](https://github.com/lancedb/lancedb/pull/6197) | Adds an index build progress callback to createIndex in the Node.js SDK. |

</details>

<details>
<summary><strong>Every project</strong>, with its most significant merged pull request</summary>

| Project | Merged | Highlight |
| --- | ---: | --- |
| [LanceDB](https://github.com/lancedb/lancedb) | 189 | [#5868](https://github.com/lancedb/lancedb/pull/5868) Write and read parameters for Node.js table creation and open |
| [Lance](https://github.com/lance-format/lance) | 100 | [#12819](https://github.com/lance-format/lance/pull/12819) Concurrent deletion-vector loads during row takes |
| [Unity Catalog](https://github.com/unitycatalog/unitycatalog) | 53 | [#2628](https://github.com/unitycatalog/unitycatalog/pull/2628) Encryption key rotation without recreating credentials |
| [T3 Code](https://github.com/pingdotgg/t3code) | 43 | [#56325](https://github.com/pingdotgg/t3code/pull/56325) Text-delta streaming for linked threads |
| [Snatch Cam](https://github.com/wesbos/snatch-cam) | 21 | [#110](https://github.com/wesbos/snatch-cam/pull/110) Keeps interrupted takes retryable when the duration read fails |
| [Tango](https://github.com/heyadam/tango) | 14 | [#77](https://github.com/heyadam/tango/pull/77) WebSocket patch for sending and receiving text and JSON |
| [PyIceberg](https://github.com/apache/iceberg-python) | 9 | [#4845](https://github.com/apache/iceberg-python/pull/4845) The expire-snapshots CLI command |
| [openxlsx2](https://github.com/JanMarvin/openxlsx2) | 7 | [#1750](https://github.com/JanMarvin/openxlsx2/pull/1750) The wb_unfreeze_pane() workbook API |
| [MLflow](https://github.com/mlflow/mlflow) | 3 | [#28962](https://github.com/mlflow/mlflow/pull/28962) Numeric comparison operators for Traces V4 assessment filters |
| [TanStack Charts](https://github.com/TanStack/charts) | 3 | [#163](https://github.com/TanStack/charts/pull/163) Gantt recipe with nested phases and dependencies |
| [TanStack Virtual](https://github.com/TanStack/virtual) | 3 | [#1484](https://github.com/TanStack/virtual/pull/1484) Removed Lit hosts no longer observe scrolling |
| [vmbridge](https://github.com/vkpdeveloper/vmbridge) | 3 | [#111](https://github.com/vkpdeveloper/vmbridge/pull/111) Skips malformed metadata files when listing servers |
| [conflicted](https://github.com/r-lib/conflicted) | 2 | [#137](https://github.com/r-lib/conflicted/pull/137) Help lookups for automatically resolved conflicts |
| [Omnigent](https://github.com/omnigent-ai/omnigent) | 2 | [#18117](https://github.com/omnigent-ai/omnigent/pull/18117) Keeps the session model when the SDK falls back to a default title |
| [haven](https://github.com/tidyverse/haven) | 1 | [#875](https://github.com/tidyverse/haven/pull/875) File encoding in meta() for SAS and SPSS files |
| [React Spectrum](https://github.com/adobe/react-spectrum) | 1 | [#10605](https://github.com/adobe/react-spectrum/pull/10605) Explicit errors for duplicate keys in collections |
| [Recharts](https://github.com/recharts/recharts) | 1 | [#7813](https://github.com/recharts/recharts/pull/7813) Radar chart cursor during keyboard navigation |
| [TanStack Hotkeys](https://github.com/TanStack/hotkeys) | 1 | [#383](https://github.com/TanStack/hotkeys/pull/383) Solid hotkey list rows persist when another hotkey changes |

</details>

[Browse my merged pull requests by project](https://github.com/greglum/greglum/blob/main/UPSTREAM.md)

## Education

- MS, Health Informatics and Analytics, Tufts University School of Medicine
- MS, Behavior Analysis, Northeastern University
- Post-baccalaureate study, Psychology, Columbia University
- BA, English, Northeastern University
