# Native MorphBench module plan

The paths below are relative to `development/src/main/native`. They describe
the target layout for C++ development. Existing files can stay in place until
work on their responsibility requires a move. Create directories with their
first implementation. Package names describe what owns a decision, independent
of the tab, command or plugin that requests it.

| Module | Packages | Owns |
|---|---|---|
| `common` | `math`, `io`, `text` | Domain-independent vectors and transforms, bounded byte I/O, hashes, encoding and numeric conversions |
| `scene` | `mesh`, `skeleton`, `pose`, `skin` | Shape and bone identities, topology, coordinate spaces, reference and live poses, skinning |
| `formats` | `nif`, `hkx`, `tri` | Decoding, original block and offset identities, byte-preserving patches, format constraints |
| `morphs` | `body`, `face`, `fields` | Field composition, sparse deltas, morph evaluation and temporary replacements |
| `physics` | `common`, `havok`, `cbpc`, `fsmp`, `ppb` | Collider geometry and constraints, provider configuration, predicted placement and interpretation of observations |
| `analysis` | `measurements`, `comparison` | Sections, seams, strain and differences between evaluated models or predicted and measured geometry |
| `rendering` | `camera`, `layers`, `png`, `html` | Projection, drawing and image or standalone viewer export from a snapshot |
| `workspace` | `catalog`, `session`, `preview`, `recipes` | Selection, revisions, synchronized snapshots, undo, validation and atomic application of user operations |
| `plugins` | `packages`, `registry`, `sdk` | ZIP validation, installation, permissions, preview ownership, SDK v1 contracts and capabilities |
| `integrations` | `mo2`, `bodyslide`, `outfit_studio`, `observations` | VFS context, tool invocation, source provenance and import of external observations |
| `interfaces` | `cli`, `http`, `desktop`, `web` | Arguments, routes, widgets, localization and presentation of errors |
| `application` | `startup`, `settings`, `migration` | Composition of services, configuration, application lifetime, update and rollback |

## Dependency direction

1. `common` has no MorphBench dependencies. `scene` uses `common`. File adapters
   produce scene objects and retain file-specific information outside them.
2. Morph and physics calculations consume scene data. Analysis and rendering
   consume evaluated results. Neither renderer nor analyzer chooses a physics
   provider or applies a morph a second time.
3. `physics/common` holds shared capsule and frame operations. Provider-specific
   rules stay in the provider package. For example, only PPB interprets Hand C1.
   PPB consumes body-local capsules without opening a NIF or invoking Havok.
4. Workspace coordinates edits across formats and domains. Plugins and interfaces
   call workspace operations. Workspace receives external data and tool services
   through narrow contracts. Application startup supplies their implementations.
   No core operation calls an HTTP route, a window or a plugin to do its work.
5. Keep test-only game adapters under `development/src/test/game`. A new
   package needs no dedicated DLL. Use CMake targets where they make a
   dependency boundary testable. Keep related operations together, split
   classes by the state they own, and use free functions for pure conversions.

## PPB example

`physics/ppb` builds as `mb_ppb` with the JSON headers and C++ standard library.
`tuning.cpp` scans source assignments and constructs the editable document.
`settings.cpp` resolves private-world switches from those controls and INI
precedence. `capsule_export.cpp` maps source bones and children to registered
keys. The CLI and HTTP imports share the scanner. A switch requesting a private
world does not establish that a particular actor was driven in the game.
