"use strict";

class Shape {
  constructor(raw) {
    this.name = raw.name;
    this.addonFrame = raw.addonFrame;
    Object.assign(this, Codec.mesh(raw));
    this.base = this.pos;
    this.pos = this.base.slice(); // Keep the decoded rest vertices for slider resets.
    this.restPose = raw.restPose ? Codec.f32(raw.restPose) : null;
    this.boneKey = Codec.i16(raw.boneKey);
    this.boneNames = raw.boneNames;
    this.heldBones = raw.heldBones;      // bones that hold vertices: they decide which capsules show
  }
  posed(sliders) {
    if (!this.restPose) return this.pos;
    if (this.poseKey === sliders) return this.posedVertices;
    const v = this.pos, m = this.restPose;
    const result = this.posedVertices ??= new Float32Array(v.length);
    for (let i = 0, j = 0; i < v.length; i += 3) {
      const x = v[i], y = v[i+1], z = v[i+2];
      for (let a = 0; a < 3; a++, j += 4)
        result[i+a] = m[j]*x + m[j+1]*y + m[j+2]*z + m[j+3];
    }
    this.poseKey = sliders;
    return result;
  }
}
