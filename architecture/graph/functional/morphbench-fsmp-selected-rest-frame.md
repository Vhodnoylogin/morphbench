# FSMP authored rest guide with a partner body offset

## morphbench-fsmp-selected-rest-frame-check

For an otherwise supported direct constraint, the nominal guide uses the
skeleton rest frame of the explicitly authored body. The selected body is A
for `frameInA` and B for `frameInB` or the supported default. When the selected
skeleton frame is available and the selected body has no center-of-mass
transform, the other body's center-of-mass transform must leave the guide
unchanged. Keep the existing unavailable behavior for an offset on the selected
body, unsupported authoring, or a missing or invalid selected skeleton frame.
Keep the selected source XML byte-exact on unchanged export.

The old reader rejected the constraint when either body declared the offset.
The exact CLAW 0.12.5 RC1 female fixture has the authored identity frame on
PreBreast and the offset on the partner Breast. Accept the two expected
PreBreast guides under the exact fixture and preserve the existing withheld
abdomen control. This covers nominal authored rest placement. Solver phase,
body registration, scaled effective limits and motion require separate evidence.

The [FSMP constraint source](https://github.com/DaymareOn/hdtSMP64/blob/e52ad960048c14e637d14fcbd65314ca017fc3b8/src/hdtSkinnedMesh/hdtGeneric6DofConstraint.cpp#L5-L11)
applies the individual rigid-body-to-node transform for each side. The provider
reference supports the selected node boundary. The retained exact XML replays
establish the tool's offline scope.
