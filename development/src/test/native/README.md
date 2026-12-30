# 0.14.0 comparison inputs

Run from the repository root with Python 3.12, the 0.14.0 PyNifly dependencies
and Node.js available. Set TEMP and TMP to a private test directory.
The old adapters and fixtures are test dependencies, never part of the C++ distribution.

```powershell
python -B development/src/test/native/surface.py
python -B development/src/test/native/reference.py "<SE test mods directory>"
python -B development/src/test/run.py
```

The surface table in surface-014.json records the released contract. Run the
Python suite on v0.14.0 for the original behavior. The numeric reference in
reference-014.json includes source SHA-256 and both weight outputs.
The reader digest serializes each shape and field label as uint32 byte length
and UTF-8 bytes, then a uint32 row count followed by packed uint16 index and
three float32 values, little endian, in source order. Explicit zero rows are
absent. Use reference.py --reader PATH to check that stream and --exe PATH
to check the JSON CLI separately or together. Never regenerate expectations
from the implementation under test.

| Contract | Positive case | Refusal or recovery | Comparison |
| --- | --- | --- | --- |
| Every CLI name and option | --help and integration/test_contract.py, test_cli.py | invalid option or missing operand | status 0/2, stream, diagnostic, JSON keys |
| Extra CLI commands | test_file_visibility.py, test_field_workspace.py, test_skeleton_nodes.py, test_slots.py, test_addons.py, test_workspace_integration.py, test_serve.py | stale input, invalid selectors, unknown modes, occupied port | values, exit code and destination files |
| HTTP GET and Launcher v1 | local tiny NIF and TRI, test_serve.py, test_launcher_protocol.py | foreign origin, missing entry, malformed index, stale PID | status, content type and keys, response assertions |
| POST workspace and physics | test_workspace_integration.py, test_ppb_workspace.py, test_skeleton_nodes.py, test_field_workspace.py | foreign origin on every path, stale or invalid edits | JSON, streamed bytes, unchanged state after refusal |
| POST add-ons | test_plugin_discovery.py, test_addon_update.py, test_addon_integration.py | foreign origin, invalid ZIP, failed mount | registry, generation, active frame |
| SDK v1 all methods | sdk_transport.cjs, out-of-order response IDs | foreign sender, bad version, malformed request/response, stale revision | promise result or error code |
| SDK host behavior | test_addon_integration.py, test_addon_previews.py, test_addon_state.py, test_addon_exports.py | stale pair, disabled frame, storage and export limits | state, pixels, geometry, event and invalidation assertions |
| Modes, tabs and actions | workspace_mode and workspace_tab for every pair, test_workspace_modes.py, test_workspace_integration.py | invalid tab after each selection, failed batches | state and rollback, hidden slots remain scriptable |
| All settings | default JSON with each key omitted individually | malformed JSON | defaults restored, unknown setting survives, malformed file untouched |
| NIF, TRI, HKX and physics files | reference.py, test_tri_patch.py, test_skeleton_nodes.py, test_ragdoll.py, test_physics_workspace.py, test_ppb_export.py | malformed data, modified source, output aliases | hashes, exact unaffected bytes, decoded values and explicit format tolerances |

Transport checks use a simulated parent. They do not substitute for host
integration or a real installed add-on. HTTP foreign-origin controls never
apply edits. The baseline suite does not launch Skyrim or certify VFS.
