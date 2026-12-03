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
  <div v-if="image" class="photo-canvas relative w-fit max-w-full">
    <img :src="image" :alt="t('photoAlt')" class="block h-auto max-h-[70vh] w-auto max-w-full" />
    <svg ref="svg" viewBox="0 0 1 1" preserveAspectRatio="none" :aria-label="t('polygon')"
      class="absolute inset-0 size-full touch-none"
      :class="drawing ? 'pointer-events-auto cursor-crosshair' : 'pointer-events-none'"
      @pointerdown="add" @pointermove="move" @pointerup="dragged=null" @pointercancel="dragged=null">
      <polygon v-for="region in regions.filter(r=>r.id!==editing?.id || !drawing)" :key="String(region.id)" :points="vertices(readPoints(region.points))" class="fill-[#4a75e855] stroke-[#1747cb] stroke-2 [vector-effect:non-scaling-stroke]" />
      <polyline v-if="drawing && points.length<3" :points="vertices(points)" class="fill-[#4a75e855] stroke-[#1747cb] stroke-2 [vector-effect:non-scaling-stroke]" />
      <polygon v-if="drawing && points.length>=3" :points="vertices(points)" class="editing fill-[#f6ba5277] stroke-[#da6800] stroke-2 [vector-effect:non-scaling-stroke]" />
      <circle v-for="(point,i) in drawing?points:[]" :key="i" :cx="point.x" :cy="point.y" r=".014" class="cursor-grab fill-white stroke-[#a44700] stroke-2 [vector-effect:non-scaling-stroke]" @pointerdown.stop="start($event,i)" />
    </svg>
  </div>
  <p v-else class="m-0 text-muted">{{ error ? t('noPhoto') : t('loading') }}</p>
  <ul class="m-0 grid list-none p-0">
    <li v-for="region in regions" :key="String(region.id)" class="flex flex-wrap items-center justify-between gap-[.45rem] border-b border-line py-[.45rem]">
      {{ targets.find(r=>r.key===`${region.entity_type}:${region.entity_id}`)?.row.name ?? t('polygon') }}
      <button type="button" :disabled="busy || drawing || !image" class="inline-flex min-h-[2.15rem] cursor-pointer items-center justify-center rounded-lg border border-line bg-paper px-[.55rem] py-[.3rem] text-fg transition-colors hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-55" @click="edit(region)">{{ t('editPolygon') }}</button>
      <button type="button" :disabled="busy || drawing" class="inline-flex min-h-[2.15rem] cursor-pointer items-center justify-center rounded-lg border border-line bg-paper px-[.55rem] py-[.3rem] text-fg transition-colors hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-55" @click="save(region)">{{ t('delete') }}</button>
    </li>
  </ul>
  <div v-if="drawing" class="grid gap-2">
    <p class="m-0 text-muted">{{ t('draw') }}</p><label class="grid gap-[.22rem] text-sm">{{ t('target') }} <select v-model="target" class="min-h-11 rounded-lg border border-control-line bg-inset px-[.7rem] py-[.44rem] text-fg transition-colors hover:border-accent/55 focus:border-accent"><option v-for="entry in targets" :key="entry.key" :value="entry.key">{{ entry.row.name }}</option></select></label>
    <div class="flex flex-wrap items-center gap-[.55rem]"><button type="button" :disabled="busy || !points.length" class="inline-flex min-h-[2.35rem] cursor-pointer items-center justify-center rounded-lg border border-line bg-paper px-[.65rem] py-[.44rem] text-fg transition-colors hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-55" @click="points.pop()">{{ t('undoPoint') }}</button><button type="button" :disabled="busy" class="inline-flex min-h-[2.35rem] cursor-pointer items-center justify-center rounded-lg border border-line bg-paper px-[.65rem] py-[.44rem] text-fg transition-colors hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-55" @click="points=[]">{{ t('clearPoints') }}</button><button type="button" :disabled="busy" class="inline-flex min-h-[2.35rem] cursor-pointer items-center justify-center rounded-lg border border-line bg-paper px-[.65rem] py-[.44rem] text-fg transition-colors hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-55" @click="drawing=false">{{ t('cancel') }}</button><button type="button" class="inline-flex min-h-[2.35rem] cursor-pointer items-center justify-center rounded-lg border border-accent bg-accent px-[.65rem] py-[.44rem] font-semibold text-accent-text transition-colors hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-55" :disabled="busy || points.length<3 || !target" @click="save()">{{ t('save') }} {{ t('polygon').toLowerCase() }}</button></div>
  </div>
  <button v-else type="button" :disabled="busy || !image || !targets.length" class="inline-flex min-h-[2.35rem] w-fit cursor-pointer items-center justify-center rounded-lg border border-line bg-paper px-[.65rem] py-[.44rem] text-fg transition-colors hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-55" @click="edit()">{{ t('addPolygon') }}</button>
  <p v-if="!targets.length" class="m-0 text-muted">{{ t('noTargets') }}</p>
  <p v-if="error" class="m-0 rounded-lg bg-danger p-[.65rem] break-words text-danger-text" role="alert">{{ error }}</p>
</template>
