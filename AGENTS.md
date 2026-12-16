# Morphbench

GitHub publishes Application and Launcher in separate releases with independent versions.
Application releases use tags such as v0.8.8; Launcher releases use tags such as launcher-v3.
Cross-link both releases and make clear that a first installation needs both packages;
ordinary Application updates reuse the installed compatible Launcher. Launcher releases
must identify the exact source that built their unchanged native package. Preserve existing
published assets referenced by immutable build pins or moderation requests. Nexus also
publishes Application and Launcher separately. Matching native dependency source stays a
separate optional developer download.

Repository: https://github.com/Vhodnoylogin/morphbench
Default branch: main
Production source: application/src/
Python package: application/src/morphbench/
Tests and reusable fixtures: application/tests/
Generated output: ignored target/ or an explicitly configured external directory

Read README.md, CLAUDE.md and application/src/CLAUDE.md before editing, then the affected module's README and docstring. Use application/src/mb.py for CLI, launcher/src/ for the host and release-build/ for packaging. Run checks with python application/tests/run.py from the checkout root. Preserve release installation paths root/Morphbench/{launcher,app,plugins}, shipped docs/ links and the /web/* HTTP routes when changing source paths.

Keep released corresponding source, source resources and reusable tests on main. Continue unfinished work on the single active development branch develop, based on the latest released main. Do not enable unfinished Physics or Body Slots in a release. Retire obsolete task branches only after a fresh origin check, integration/unique-commit verification and inspection of every linked worktree; preserve unpublished changes, required branches, historical tags and release assets. Coordinate worktrees still in use rather than deleting their directories.

Track maintained source and authored resources. Generated icons, DLL/EXE/PEX/ESP files, generated NIF/TRI variants, archives, staging trees and reports belong in ignored target/ or an explicit external output directory, including when Git LFS could store them. Keep authoritative binary inputs only with provenance, licence and role under the appropriate source-resource hierarchy. Keep credentials, local settings, raw captures and live saves outside Git. Before saving, record the result and next step in English in the task report or goal.

Build a release from a known source commit with pinned dependencies, record its archive hash and source identity, and publish downloadable output as release assets. release-build/runtime-lock.json pins the separately versioned Runtime archive, native source commit, Python and inventory hash. Source builds and reused-Runtime builds must match this build pin; installed Application schema 2 checks API/ABI compatibility instead of an exact Runtime hash. A full native rebuild is a separate development format; do not republish it under frozen v1 identity. Validate actual archive contents and every supported installation choice. The normal release is one complete working archive. Morphbench's Application + Launcher/Runtime split is a documented installation exception: first installation requires both packages, Application pins the separately versioned Runtime, and later Application updates preserve those native files. Verify both archives and the assembled installation; this is not permission to create additional base/trial packages. Nexus display names are descriptive and version-free for the next publication; use the separate version field. Preserve historical publication receipts and owner-authored posts.

Other mods and independently released add-ons live in separate repositories. Declare shared code through an explicit pinned dependency rather than copying it here. Treat Skyrim-Mods branches as legacy sources. Before committing or pushing, check git remote -v and explicitly identify Vhodnoylogin/morphbench.

End-user packaging follows the owner's standing runtime-only boundary in ai-project-meta `infrastructure/admin/knowledge/release-branches.md` (clarification published at 55e5087852e6ac9c5037b3aeccb3812fa617e7eb). Ship files needed to install/run/use Morphbench, required copyright/licence/source-availability notices and brief user instructions. Necessary Python/JavaScript, the interpreter and runtime libraries remain runtime files. Keep extra C#/C++ source bundles, compilers/toolchains, developer rebuild directions and test fixtures in GitHub or an explicitly separate SDK/source/test product. Identify matching source and build directions by the exact release commit; public visibility alone grants no redistribution rights. Preserve every applicable licence obligation.

Launcher v2 introduces bootstrap/server protocol 1 in Application-owned Python. Preserve its native contract and adapters for shipped EXEs; keep path discovery, settings and future API adaptation out of C#. New Runtime user archives exclude developer build/source material; Application uses separate brief package instructions and immutable source notices. Historical Runtime v1 and release assets remain unchanged. See application/src/docs/launcher-protocol.md and docs/building.md for the boundary and qualification requirements.

Development Launcher v3 is a fixed two-method native host: bundled Python + shim, opaque argv forwarding, wait/exit code. UI, lifecycle, diagnostics and discovery belong to Application. Preserve released v1/v2 adapters and launcher-state/cwd behavior. Runtime launcherHostProtocol and App launcherHostProtocols declare host capability separately from native library API/ABI; install the updated App before the new host. Do not add policy back to C# or system interpreter discovery around the fixed bootstrap.

Application presenters stage selections/exports through the facade's edit_session instead of cloning its private owner fields or publishing __dict__ themselves. Commit transfers ownership and invalidates the staged facade; do not retain its mutable owner references. Keep pure validation inputs explicit (recipe identity, add-on state limits), Config defaults isolated between instances, and existing CLI/HTTP/plugin contracts unchanged.

Prefer the documented HTTP API for automation of the running tool and the MO2 bridge for launching it under MO2. Use the UI for operations absent from the API or visual checks. Available Morphbench HTTP routes and examples are documented in application/src/docs/http.md; do not assume additional routes exist. Use application/src/mb.py for file-based batch calculations.
