# `worker.glb`: how it was made

Licence, source and checksums: `LICENSE` beside this file (Quaternius, Universal Animation Library, CC0 1.0).

`src/scene/humanRig.ts` needs the `DEF-*` skeleton of this rig and six clips. The official download ships 46 clips (6.67 MB), so the other 40 and the binary data only they used are removed. Nothing else changes: no compression (the loader is called without Draco or meshopt), no rescale, no renaming.

1. Download `https://opengameart.org/sites/default/files/universal_animation_librarystandard.zip` and check its SHA-256 against `LICENSE`.
2. Take `Animation Library[Standard]/Godot/AnimationLibrary_Godot_Standard.glb` from it.
3. Save the script below as `trim-glb.mjs` (Node 18 or newer, no packages) and run:

   ```sh
   node trim-glb.mjs AnimationLibrary_Godot_Standard.glb worker.glb \
     Walk_Loop Idle_Loop Idle_Talking_Loop Sitting_Exit Sitting_Idle_Loop Sitting_Talking_Loop
   ```

   The output matches the SHA-256 in `LICENSE`.

```js
// Keep only the named animations of a GLB; drop accessors/bufferViews nothing else uses. No dependencies.
// usage: node trim-glb.mjs <in.glb> <out.glb> <clip> [clip...]
import { readFileSync, writeFileSync } from "node:fs";

const [input, output, ...keep] = process.argv.slice(2);
const src = readFileSync(input);
if (src.readUInt32LE(0) !== 0x46546c67) throw new Error("not a GLB");
const jsonLen = src.readUInt32LE(12);
const gltf = JSON.parse(src.subarray(20, 20 + jsonLen).toString("utf8"));
const binStart = 20 + jsonLen + 8;
const bin = src.subarray(binStart, binStart + src.readUInt32LE(20 + jsonLen));

const missing = keep.filter((n) => !gltf.animations.some((a) => a.name === n));
if (missing.length) throw new Error(`missing clips: ${missing.join(", ")}`);
gltf.animations = keep.map((n) => gltf.animations.find((a) => a.name === n));

const used = new Set();
for (const m of gltf.meshes) for (const p of m.primitives) {
  Object.values(p.attributes).forEach((i) => used.add(i));
  if (p.indices !== undefined) used.add(p.indices);
  for (const t of p.targets ?? []) Object.values(t).forEach((i) => used.add(i));
}
for (const s of gltf.skins ?? []) if (s.inverseBindMatrices !== undefined) used.add(s.inverseBindMatrices);
for (const a of gltf.animations) for (const s of a.samplers) { used.add(s.input); used.add(s.output); }
if ((gltf.images ?? []).length) throw new Error("images not handled");

const accMap = new Map();
const accessors = [];
gltf.accessors.forEach((a, i) => { if (used.has(i)) { accMap.set(i, accessors.length); accessors.push(a); } });
const viewMap = new Map();
const views = [];
const chunks = [];
let offset = 0;
for (const a of accessors) {
  if (a.sparse) throw new Error("sparse accessors not handled");
  if (a.bufferView === undefined || viewMap.has(a.bufferView)) continue;
  const v = gltf.bufferViews[a.bufferView];
  const pad = (4 - (offset % 4)) % 4;
  if (pad) { chunks.push(Buffer.alloc(pad)); offset += pad; }
  chunks.push(bin.subarray(v.byteOffset ?? 0, (v.byteOffset ?? 0) + v.byteLength));
  viewMap.set(a.bufferView, views.length);
  views.push({ ...v, buffer: 0, byteOffset: offset });
  offset += v.byteLength;
}
for (const a of accessors) if (a.bufferView !== undefined) a.bufferView = viewMap.get(a.bufferView);
gltf.accessors = accessors;
gltf.bufferViews = views;
for (const m of gltf.meshes) for (const p of m.primitives) {
  for (const k of Object.keys(p.attributes)) p.attributes[k] = accMap.get(p.attributes[k]);
  if (p.indices !== undefined) p.indices = accMap.get(p.indices);
  for (const t of p.targets ?? []) for (const k of Object.keys(t)) t[k] = accMap.get(t[k]);
}
for (const s of gltf.skins ?? []) if (s.inverseBindMatrices !== undefined) s.inverseBindMatrices = accMap.get(s.inverseBindMatrices);
for (const a of gltf.animations) for (const s of a.samplers) { s.input = accMap.get(s.input); s.output = accMap.get(s.output); }

const binOut = Buffer.concat([...chunks, Buffer.alloc((4 - (offset % 4)) % 4)]);
gltf.buffers = [{ byteLength: binOut.length }];
let json = Buffer.from(JSON.stringify(gltf), "utf8");
json = Buffer.concat([json, Buffer.alloc((4 - (json.length % 4)) % 4, 0x20)]);
const header = Buffer.alloc(12);
header.writeUInt32LE(0x46546c67, 0); header.writeUInt32LE(2, 4);
header.writeUInt32LE(12 + 8 + json.length + 8 + binOut.length, 8);
const ch = (len, type) => { const b = Buffer.alloc(8); b.writeUInt32LE(len, 0); b.writeUInt32LE(type, 4); return b; };
writeFileSync(output, Buffer.concat([header, ch(json.length, 0x4e4f534a), json, ch(binOut.length, 0x004e4942), binOut]));
console.log(`${output}: ${gltf.animations.length} clips, ${accessors.length} accessors, ${views.length} views, ${12 + 16 + json.length + binOut.length} bytes`);
```
