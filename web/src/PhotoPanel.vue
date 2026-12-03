<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { VueDraggable } from "vue-draggable-plus";
import { GripVertical, ImagePlus } from "lucide-vue-next";
import { t } from "./i18n";
import { deletionGroup, entryOrder, id, live, type Row, upsert } from "./inventory";
import { useInventory } from "./store";
import PolygonEditor from "./PolygonEditor.vue";
import ConfirmAction from "./ConfirmAction.vue";

const props=defineProps<{entityType:string;entityId:string}>();
const store=useInventory();
const photos=computed(()=>live(store.snapshot!.tables.photos).filter(p=>p.entity_type===props.entityType && p.entity_id===props.entityId).sort(entryOrder));
const order=ref<Row[]>([]);
const dirty=ref(false);
const replacing=ref<Row>();
const activeId=ref<string>();
const active=computed(()=>photos.value.find(p=>p.id===activeId.value));
const busy=ref(false); const error=ref("");
watch(photos, data=> { if (!dirty.value) order.value=data; if (!data.some(p=>p.id===activeId.value)) activeId.value=data[0]?.id as string | undefined; },{immediate:true});
async function run(action:()=>Promise<unknown>) { busy.value=true; error.value=""; try { await action(); } catch(e) { error.value=(e as Error).message; } finally { busy.value=false; } }
function fileSelected(event:Event, row?:Row) {
  const input=event.target as HTMLInputElement;
  const file=input.files?.[0]; input.value="";
  if (!file) return;
  const basis=store.snapshot!;
  const photoId=String(row?.id ?? id());
  void run(async()=> {
    const {id:blob_id}=await store.upload(file,basis);
    // Clear cached dimensions on replacement; the same UUID keeps its polygons.
    const result=await store.push([upsert("photos",{id:photoId,entity_type:props.entityType,entity_id:props.entityId,blob_id,
      sort_order:row?.sort_order ?? (Math.max(-1,...photos.value.map(p=>Number(p.sort_order)))+1), width:null,height:null,processing_preset:null},row)],false,basis);
    if (!result.conflicts.length) { replacing.value=undefined; activeId.value=photoId; }
  });
}
function saveOrder() {
  return run(async()=> {
    await store.push(order.value.map((p,i)=>upsert("photos",{id:p.id,sort_order:i},p)),true);
    dirty.value=false; order.value=photos.value;
  });
}
function shift(i:number,delta:number) {
  const list=[...order.value];
  [list[i],list[i+delta]]=[list[i+delta],list[i]];
  order.value=list; dirty.value=true;
}
function removePhoto(row:Row) { return run(()=>store.push(deletionGroup(store.snapshot!.tables,[{table:"photos",row}]),true)); }
</script>

<template>
  <section class="grid gap-[.85rem] rounded-[.85rem] border border-line bg-paper p-[clamp(.8rem,2vw,1.4rem)]" aria-labelledby="editor-photos-title">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h3 id="editor-photos-title" class="m-0 text-[1.05rem] font-semibold">{{ t('photos') }}</h3>
      <label class="relative inline-flex min-h-[2.35rem] cursor-pointer items-center justify-center gap-[.4rem] rounded-lg border border-line bg-paper px-[.65rem] py-[.44rem] transition-colors hover:bg-accent-soft">
        <ImagePlus :size="17" aria-hidden="true" />{{ t('photoUpload') }}
        <input class="sr-only" :disabled="busy || store.writing" type="file" accept="image/jpeg,image/png,image/webp" @change="fileSelected($event)" />
      </label>
    </div>
    <p v-if="!order.length" class="m-0 text-sm text-muted">{{ t('noPhotos') }}</p>
    <div v-else class="grid gap-2">
      <VueDraggable v-model="order" handle=".grip" :disabled="busy" @update="dirty=true">
        <div v-for="(row,i) in order" :key="String(row.id)" class="flex flex-wrap items-center gap-[.45rem] border-b border-line py-[.45rem]">
          <GripVertical class="grip cursor-grab text-muted" :size="17" aria-hidden="true" />
          <button type="button" :aria-pressed="activeId===row.id" class="inline-flex min-h-[2.15rem] cursor-pointer items-center justify-center rounded-lg border border-line bg-paper px-[.55rem] py-[.3rem] text-fg transition-colors hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-55 aria-pressed:bg-accent-soft" @click="activeId=String(row.id)">{{ t('photos') }} {{i+1}}</button>
          <button type="button" :aria-label="`${t('sort_order')} ↑ ${i+1}`" :disabled="i===0 || busy" class="inline-flex min-h-[2.15rem] cursor-pointer items-center justify-center rounded-lg border border-line bg-paper px-[.55rem] py-[.3rem] text-fg transition-colors hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-55" @click="shift(i,-1)">↑</button>
          <button type="button" :aria-label="`${t('sort_order')} ↓ ${i+1}`" :disabled="i===order.length-1 || busy" class="inline-flex min-h-[2.15rem] cursor-pointer items-center justify-center rounded-lg border border-line bg-paper px-[.55rem] py-[.3rem] text-fg transition-colors hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-55" @click="shift(i,1)">↓</button>
        </div>
      </VueDraggable>
      <button v-if="dirty" :disabled="busy" type="button" class="inline-flex min-h-[2.35rem] w-fit cursor-pointer items-center justify-center rounded-lg border border-line bg-paper px-[.65rem] py-[.44rem] text-fg transition-colors hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-55" @click="saveOrder">{{ t('photoSaveOrder') }}</button>
    </div>
    <div v-if="active" class="mt-3 grid gap-2">
      <div class="flex flex-wrap items-center gap-[.55rem]">
        <button type="button" :disabled="busy" class="inline-flex min-h-[2.35rem] cursor-pointer items-center justify-center rounded-lg border border-line bg-paper px-[.65rem] py-[.44rem] text-fg transition-colors hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-55" @click="replacing=active">{{ t('photoReplace') }}</button>
        <label v-if="replacing?.id===active.id" class="grid gap-[.25rem] text-[.9rem]">{{ t('file') }}<input :disabled="busy" type="file" accept="image/jpeg,image/png,image/webp" class="max-w-full text-[.9rem]" @change="fileSelected($event,replacing)" /></label>
        <ConfirmAction :label="t('photoDelete')" :message="t('deleteConfirm')" :disabled="busy" @action="removePhoto(active!)" />
      </div>
      <PolygonEditor :key="String(active.id)" :photo="active" />
    </div>
    <p v-if="error" role="alert" class="m-0 rounded-lg bg-danger p-[.65rem] break-words text-danger-text">{{ error }}</p>
  </section>
</template>
