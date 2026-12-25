"use strict";

// ---- the core's data, in the shape it was embedded into the page --------------------------
class Shape {
  constructor(raw) {
    this.name = raw.name;
    this.addonFrame = raw.addonFrame;
    this.base = Codec.f32(raw.vertices);          // the vertices as they came, never touched
    this.restPose = raw.restPose ? Codec.f32(raw.restPose) : null;
    this.pos = new Float32Array(this.base);        // the vertices with the sliders applied
    this.nrm = new Float32Array(this.base.length); // vertex normals over the deformed positions
    this.count = raw.vertexCount;
    this.tris = Codec.index(raw.triangles, raw.indexType);
    this.triCount = this.tris.length / 3;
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

class Deltas {
  // Prefer exact Float32 data. The compact stream reconstructs the same values when exact.
  constructor(raw) {
    this.indices = Codec.index(raw.indices, raw.indexType);
    this.offsets = raw.exactOffsets ? Codec.f32(raw.exactOffsets) :
      Float32Array.from(Codec.i16(raw.offsets), (value) => raw.scale * value);
    this.count = raw.count;
  }
  applyTo(pos, amount) {
    const k = Math.fround(amount), idx = this.indices, offsets = this.offsets;
    for (let i = 0, n = idx.length; i < n; i++) {
      const v = idx[i] * 3, j = i * 3;
      // Match the core's Float32 multiplication, then round the sum when writing to pos.
      for (let axis = 0; axis < 3; axis++) {
        pos[v + axis] += Math.fround(k * offsets[j + axis]);
      }
    }
  }
  lengthsInto(out) {
    const idx = this.indices, offsets = this.offsets;
    for (let i = 0, n = idx.length; i < n; i++) {
      const j = i * 3;
      out[idx[i]] = Math.hypot(offsets[j], offsets[j + 1], offsets[j + 2]);
    }
  }
}

class Strain {
  constructor(raw) {
    this.indices = Codec.index(raw.indices, raw.indexType);
    this.values = Codec.u8(raw.values);
    this.max = raw.max;
  }
  valuesInto(out) {
    const idx = this.indices, v = this.values, k = this.max / 255.0;
    for (let i = 0, n = idx.length; i < n; i++) out[idx[i]] = v[i] * k;
  }
}

// A chunk of collider geometry - the capsules of one bone, or the bumper - exactly as the
// facade's collider_meshes() and bumper_mesh() hand it over: already in world coordinates and
// without morphs, so the sliders never move it and its normals are computed once. The fields
// are the same as Shape's - the renderer does not care which of the two it got; `bone` is the
// bone the chunk hangs on (null for the bumper).
class ColliderMesh {
  constructor(name, raw, bone) {
    this.name = name;
    this.bone = bone === undefined ? null : bone;
    this.pos = Codec.f32(raw.vertices);
    this.count = raw.vertexCount;
    this.tris = Codec.index(raw.triangles, raw.indexType);
    this.triCount = this.tris.length / 3;
    this.nrm = vertexNormals(this.pos, this.tris, new Float32Array(this.pos.length));
  }
}
