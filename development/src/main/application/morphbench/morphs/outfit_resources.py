"""Official Outfit Studio 6.2.0 resources used for unattended Skyrim project export."""
from pathlib import Path

EXECUTABLE = "eebefe8c59df08fe51e3452a0ef1c7d8533f05372e5d57eb6ea7913e016cfca4"
RESOURCES = "b88ad0e50d4c77ba80d3d33cca442029f8f53822dab2f25ef96eadc25e02450a"
_PATTERNS = {
    "res/images/*.svg": ("AlphaBrush AlphaBrush_d Bones Bones_d CollapseVertex CollapseVertex_d ColorBrush ColorBrush_d "
                          "DeflateBrush DeflateBrush_d EdgeSlide EdgeSlide_d EditConnected EditConnected_d FlipEdge "
                          "FlipEdge_d Floor Floor_d InflateBrush InflateBrush_d Lighting LoadProj LoadProj_d MaskBrush "
                          "MaskBrush_d Merge Merge_d MoveBrush MoveBrush_d MoveVertex MoveVertex_d NewProj NewProj_d "
                          "Nodes Nodes_d Pivot Pivot_d Redo Redo_d RestrictNormal RestrictNormal_d RestrictPlane "
                          "RestrictPlane_d RestrictSurface RestrictSurface_d RopeSelection RopeSelection_d RotateTool "
                          "RotateTool_d SeamEdges SeamEdges_d SelectBrush SelectBrush_d SmoothBrush SmoothBrush_d "
                          "SplitEdge SplitEdge_d Textures Tints TransformTool TransformTool_d UndiffBrush UndiffBrush_d "
                          "Undo Undo_d VertexColors VertexEdit VertexEdit_d ViewBack ViewBack_d ViewFront ViewFront_d "
                          "ViewLeft ViewLeft_d ViewPerspective ViewPerspective_d ViewRight ViewRight_d WeightBrush "
                          "WeightBrush_d Weld Weld_d Wireframe XMirror XMirror_d"),
    "res/images/*.png": ("BodySlide Discord EditSmall EditSmall_d EditSmall_green FavoriteStar FavoriteStarEmpty "
                          "GitHub LoadProj_sm NoImg OutfitStudio PayPal PopIn PopOut Settings greygrid greygrid_inv "
                          "icoBrokenBone icoBrokenBoneChange icoChange icoInvisible icoNone icoVisible icoWireframe "
                          "save whitegrid"),
    "res/shaders/*.frag": ("default fo4_default fullscreentri hdri_background hdri_equirect hdri_prefilter normalshade "
                            "ob_default points primitive sf_default sk_truepbr"),
    "res/shaders/*.vert": ("default fo4_default fullscreentri normalshade ob_default points primitive sf_default "
                            "sk_truepbr"),
    "res/shaders/*.glsl": ("pbr_common"),
    "res/*.nif": ("skeleton_female_sse skeleton_male_sse"),
    "res/xrc/*.xrc": ("About Actions AddProject ArchiveBrowser Automation BatchBuild BodySlide ConvertBodyReference "
                       "EditUV GroupManager ImportDialog NormalsGenDlg OutfitStudio Project SavePreset Settings "
                       "Setup ShapeProperties Skeleton Slider SliderDataImport WeightCopy"),
}


def resources():
    return sorted((Path(pattern.replace("*", stem)) for pattern, names in _PATTERNS.items()
                   for stem in names.split()), key=Path.as_posix)
