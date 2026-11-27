<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { t } from "./i18n";
import { id, live, remove, upsert, type Row } from "./inventory";
import { useInventory } from "./store";

interface Point { x:number; y:number }
const props=defineProps<{photo:Row}>(); const store=useInventory();
const image=ref(""); const error=ref(""); const drawing=ref(false); const busy=ref(false);
const editing=ref<Row>(); const target=ref(""); const points=ref<Point[]>([]); const svg=ref<SVGSVGElement>();
let dragged: number | null=null;
watch(()=>props.photo.blob_id, async (blob,_old,onCleanup)=> {
  let alive=true; let url=""; image.value=""; error.value="";
  onCleanup(()=> {alive=false; if (url) URL.revokeObjectURL(url);});
  if (!blob) return;
  try { const data=await store.loadPhoto(String(blob)); if (alive) {url=URL.createObjectURL(data); image.value=url;} }
  catch(e) { if (alive) error.value=(e as Error).message; }
},{immediate:true});
const regions=computed(()=>live(store.snapshot!.tables.regions).filter(r=>r.photo_id===props.photo.id));
const targets=computed(()=>[
  ...live(store.snapshot!.tables.zones).map(row=>({ row,key:`zone:${row.id}` })),
  ...live(store.snapshot!.tables.containers).filter(r=>!r.is_default).map(row=>({ row,key:`container:${row.id}` })),
]);
function readPoints(raw:Row[string]):Point[] { try { return JSON.parse(String(raw)); } catch { return []; } }
function vertices(points:Point[]) { return points.map(p=>`${p.x},${p.y}`).join(" "); }
function edit(row?:Row) {
  error.value=""; editing.value=row;
  target.value=row ? `${row.entity_type}:${row.entity_id}` : targets.value[0]?.key ?? "";
  points.value=row ? readPoints(row.points) : [];
  drawing.value=true;
}
function coordinates(e:PointerEvent):Point {
  const rect=svg.value!.getBoundingClientRect(); const clamp=(v:number)=>Math.round(Math.min(1,Math.max(0,v))*1000000)/1000000;
  return {x:clamp((e.clientX-rect.x)/rect.width), y:clamp((e.clientY-rect.y)/rect.height)};
}
function add(e:PointerEvent) { if (drawing.value) points.value.push(coordinates(e)); }
function start(e:PointerEvent,i:number) { dragged=i; svg.value!.setPointerCapture(e.pointerId); }
function move(e:PointerEvent) { if (dragged!==null) points.value[dragged]=coordinates(e); }
async function save(row?:Row) {
  error.value=""; busy.value=true;
  try {
    const vertexTarget=target.value.indexOf(":");
    await store.push([row ? remove("regions",row) : upsert("regions",{id:editing.value?.id ?? id(), photo_id:props.photo.id, entity_type:target.value.slice(0,vertexTarget),entity_id:target.value.slice(vertexTarget+1),points:JSON.stringify(points.value)},editing.value)]);
    if (!row) drawing.value=false;
  } catch(e) { error.value=(e as Error).message; }
  finally { busy.value=false; }
}
</script>

<template>
  <div v-if="image" class="photo-canvas" :class="{ drawing }">
    <img :src="image" :alt="t('photoAlt')" />
    <svg ref="svg" viewBox="0 0 1 1" preserveAspectRatio="none" :aria-label="t('polygon')"
      @pointerdown="add" @pointermove="move" @pointerup="dragged=null" @pointercancel="dragged=null">
      <polygon v-for="region in regions.filter(r=>r.id!==editing?.id || !drawing)" :key="String(region.id)" :points="vertices(readPoints(region.points))" class="polygon" />
      <polyline v-if="drawing && points.length<3" :points="vertices(points)" class="polygon" />
      <polygon v-if="drawing && points.length>=3" :points="vertices(points)" class="polygon editing" />
      <circle v-for="(point,i) in drawing?points:[]" :key="i" :cx="point.x" :cy="point.y" r=".014" @pointerdown.stop="start($event,i)" />
    </svg>
  </div>
  <p v-else class="muted">{{ error ? t('noPhoto') : t('loading') }}</p>
  <ul class="compact-list">
    <li v-for="region in regions" :key="String(region.id)">
      {{ targets.find(r=>r.key===`${region.entity_type}:${region.entity_id}`)?.row.name ?? t('polygon') }}
      <button type="button" :disabled="busy || drawing || !image" @click="edit(region)">{{ t('editPolygon') }}</button>
      <button type="button" :disabled="busy || drawing" @click="save(region)">{{ t('delete') }}</button>
    </li>
  </ul>
  <div v-if="drawing" class="grid gap-2">
    <p>{{ t('draw') }}</p><label>{{ t('target') }} <select v-model="target"><option v-for="entry in targets" :key="entry.key" :value="entry.key">{{ entry.row.name }}</option></select></label>
    <div class="actions"><button type="button" :disabled="busy || !points.length" @click="points.pop()">{{ t('undoPoint') }}</button><button type="button" :disabled="busy" @click="points=[]">{{ t('clearPoints') }}</button><button type="button" :disabled="busy" @click="drawing=false">{{ t('cancel') }}</button><button type="button" class="primary" :disabled="busy || points.length<3 || !target" @click="save()">{{ t('save') }} {{ t('polygon').toLowerCase() }}</button></div>
  </div>
  <button v-else type="button" :disabled="busy || !image || !targets.length" @click="edit()">{{ t('addPolygon') }}</button>
  <p v-if="!targets.length" class="muted">{{ t('noTargets') }}</p>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
</template>
