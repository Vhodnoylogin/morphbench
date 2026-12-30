"use strict";

// Keep this entry point for plugins testing their sliders against the host in Node.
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
