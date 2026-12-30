"use strict";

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
