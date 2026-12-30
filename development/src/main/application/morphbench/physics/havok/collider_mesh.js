"use strict";

// World-space vertices never deform with the sliders. The bumper has no bone.
class ColliderMesh {
  constructor(name, raw, bone = null) {
    this.name = name;
    this.bone = bone;
    Object.assign(this, Codec.mesh(raw));
    vertexNormals(this.pos, this.tris, this.nrm);
  }
}
