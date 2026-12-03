<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { Dialog, DialogPanel, DialogTitle } from "@headlessui/vue";
import { ChevronDown, Plus, X } from "lucide-vue-next";
import { t } from "./i18n";
import { api } from "./api";
import { live, remove, upsert, type Row, type Table } from "./inventory";
import { useInventory } from "./store";

const props=defineProps<{itemId:string}>();
const store=useInventory();
const tables=computed(()=>store.snapshot!.tables);
const rows = (table:Table) => live(tables.value[table]);
const field=ref(""); const value=ref(""); const other=ref(""); const roleHere=ref(""); const roleThere=ref("");
const relationQuery=ref(""); const relationHits=ref<{id:string;name:string}[]>([]); const relationSearching=ref(false); const relationOpen=ref(false);
const error=ref("");
let relationTimer: ReturnType<typeof setTimeout> | undefined;
let relationSeq=0;
const modal=ref<"tags"|"fields">();
const tags=computed(()=>rows("item_tags").filter(r=>r.item_id===props.itemId));
const values=computed(()=>rows("item_custom_fields").filter(r=>r.item_id===props.itemId));
const links=computed(()=>rows("item_relations").filter(r=>r.item_a_id===props.itemId || r.item_b_id===props.itemId));
const availableTags=computed(()=>rows("tags").filter(tag=>!tags.value.some(row=>row.tag_id===tag.id)));
function name(table:Table,id:Row[string]) { return rows(table).find(row=>row.id===id)?.name ?? id; }
const hasKey=(table:Table,a:string,b:string) => tables.value[table].find(r => table==="item_tags" ? r.item_id===a && r.tag_id===b : table==="item_custom_fields" ? r.item_id===a && r.custom_field_id===b : r.item_a_id===a && r.item_b_id===b);
async function run(action:()=>Promise<unknown>) { error.value=""; try { await action(); } catch(e) { error.value=(e as Error).message; } }
function addTag(tagId:string) { return run(async()=> { await store.push([upsert("item_tags",{item_id:props.itemId,tag_id:tagId},hasKey("item_tags",props.itemId,tagId))]); modal.value=undefined; }); }
function setField() { return run(async()=> { await store.push([upsert("item_custom_fields",{item_id:props.itemId,custom_field_id:field.value,value:value.value}, hasKey("item_custom_fields",props.itemId,field.value))]); field.value=""; value.value=""; modal.value=undefined; }); }
function chooseRelation(row:{id:string;name:string}) { other.value=row.id; relationQuery.value=row.name; relationOpen.value=false; }
function setLink() { return run(async()=> {
  const [a,b]=[props.itemId,other.value].sort(); const forward=a===props.itemId;
  await store.push([upsert("item_relations",{item_a_id:a,item_b_id:b,role_a:forward?roleHere.value:roleThere.value,role_b:forward?roleThere.value:roleHere.value},hasKey("item_relations",a,b))]);
  other.value=""; relationQuery.value=""; relationHits.value=[]; relationOpen.value=false; roleHere.value=roleThere.value="";
}); }
function drop(table:Table,row:Row) { return run(()=>store.push([remove(table,row)])); }
async function searchRelations() {
  const query=relationQuery.value.trim(); const seq=++relationSeq;
  if (!query) { relationHits.value=[]; relationSearching.value=false; return; }
  relationSearching.value=true;
  try {
    const reply=await (await api(`/search?q=${encodeURIComponent(query)}&limit=20`,store.token)).json();
    if (seq===relationSeq) relationHits.value=reply.items.filter((row:{id:string})=>row.id!==props.itemId);
  } catch (e) { if (seq===relationSeq) error.value=(e as Error).message; }
  finally { if (seq===relationSeq) relationSearching.value=false; }
}
watch(relationQuery,()=>{ clearTimeout(relationTimer); relationTimer=setTimeout(searchRelations,250); });
onBeforeUnmount(()=>clearTimeout(relationTimer));
</script>

<template>
  <details open class="group rounded-xl border border-line bg-paper">
    <summary class="flex cursor-pointer list-none flex-wrap items-center gap-2 px-[clamp(.8rem,2vw,1.4rem)] py-[.85rem] font-semibold [&::-webkit-details-marker]:hidden">
      {{ t('links') }}
      <span v-if="tags.length + values.length + links.length" class="grid min-h-6 min-w-6 place-items-center rounded-full bg-accent-soft px-2 text-sm font-bold text-accent">{{ tags.length + values.length + links.length }}</span>
      <ChevronDown class="ml-auto flex-none text-muted transition-transform group-open:rotate-180" :size="17" aria-hidden="true" />
    </summary>
    <div class="grid gap-4 px-[clamp(.8rem,2vw,1.4rem)] pb-[clamp(.8rem,2vw,1.4rem)]">
      <section class="grid gap-2" aria-labelledby="item-tags-title">
        <header class="flex items-center justify-between gap-2"><h3 id="item-tags-title" class="m-0 text-sm font-semibold">{{ t('tags') }}</h3><button type="button" class="grid size-8 cursor-pointer place-items-center rounded-lg border border-line bg-paper text-fg transition-colors hover:bg-accent-soft hover:text-accent disabled:cursor-not-allowed disabled:opacity-55" :disabled="store.writing || !availableTags.length" :aria-label="t('addTag')" :title="t('addTag')" @click="modal='tags'"><Plus :size="16" aria-hidden="true" /></button></header>
        <ul v-if="tags.length" class="m-0 grid list-none gap-1 p-0"><li v-for="r in tags" :key="String(r.tag_id)" class="flex items-center justify-between gap-2 rounded-lg bg-bg px-3 py-2 text-sm">{{ name('tags',r.tag_id) }}<button type="button" class="cursor-pointer border-0 bg-transparent p-1 text-muted hover:text-danger-text" :disabled="store.writing" :aria-label="t('delete')" @click="drop('item_tags',r)"><X :size="15" aria-hidden="true" /></button></li></ul>
        <p v-else class="m-0 text-sm text-muted">—</p>
      </section>
      <section class="grid gap-2" aria-labelledby="item-fields-title">
        <header class="flex items-center justify-between gap-2"><h3 id="item-fields-title" class="m-0 text-sm font-semibold">{{ t('custom_fields') }}</h3><button type="button" class="grid size-8 cursor-pointer place-items-center rounded-lg border border-line bg-paper text-fg transition-colors hover:bg-accent-soft hover:text-accent disabled:cursor-not-allowed disabled:opacity-55" :disabled="store.writing" :aria-label="t('addValue')" :title="t('addValue')" @click="modal='fields'"><Plus :size="16" aria-hidden="true" /></button></header>
        <ul v-if="values.length" class="m-0 grid list-none gap-1 p-0"><li v-for="r in values" :key="String(r.custom_field_id)" class="flex items-center justify-between gap-2 rounded-lg bg-bg px-3 py-2 text-sm"><span>{{ name('custom_fields',r.custom_field_id) }}: {{ r.value }}</span><button type="button" class="cursor-pointer border-0 bg-transparent p-1 text-muted hover:text-danger-text" :disabled="store.writing" :aria-label="t('delete')" @click="drop('item_custom_fields',r)"><X :size="15" aria-hidden="true" /></button></li></ul>
        <p v-else class="m-0 text-sm text-muted">—</p>
      </section>
      <section class="grid gap-2" aria-labelledby="item-relations-title">
        <header><h3 id="item-relations-title" class="m-0 text-sm font-semibold">{{ t('item_relations') }}</h3></header>
        <ul v-if="links.length" class="m-0 grid list-none gap-1 p-0"><li v-for="r in links" :key="`${r.item_a_id}/${r.item_b_id}`" class="flex items-center justify-between gap-2 rounded-lg bg-bg px-3 py-2 text-sm"><span>{{ name('items',r.item_a_id===itemId?r.item_b_id:r.item_a_id) }} · {{ r.role_a }} / {{ r.role_b }}</span><button type="button" class="cursor-pointer border-0 bg-transparent p-1 text-muted hover:text-danger-text" :disabled="store.writing" :aria-label="t('delete')" @click="drop('item_relations',r)"><X :size="15" aria-hidden="true" /></button></li></ul>
        <form class="flex flex-wrap items-end gap-[.55rem]" @submit.prevent="setLink"><label class="grid min-w-[14rem] flex-1 gap-[.22rem] text-sm">{{ t('relatedItem') }} <div class="relative"><input v-model="relationQuery" required autocomplete="off" class="min-h-11 w-full rounded-lg border border-control-line bg-inset px-[.7rem] py-[.44rem] pr-9 text-fg" :placeholder="t('search')" role="combobox" aria-autocomplete="list" :aria-expanded="relationOpen" @focus="relationOpen=true" @input="other=''" /><span v-if="relationSearching" class="absolute right-3 top-1/2 size-4 -translate-y-1/2 animate-spin rounded-full border-2 border-muted border-t-accent" aria-label="Searching" /><div v-if="relationOpen && (relationHits.length || relationSearching)" class="absolute inset-x-0 top-[calc(100%+.3rem)] z-20 grid max-h-60 overflow-auto rounded-lg border border-line bg-paper p-1 shadow-lg" role="listbox"><button v-for="r in relationHits" :key="String(r.id)" type="button" class="flex w-full items-center rounded-md px-3 py-2 text-left text-fg hover:bg-accent-soft" role="option" :aria-selected="other===r.id" @mousedown.prevent="chooseRelation(r)">{{ r.name }}</button></div></div></label><label class="grid gap-[.22rem] text-sm">{{ t('role_a') }} <input v-model="roleHere" class="min-h-11 rounded-lg border border-control-line bg-inset px-[.7rem] py-[.44rem] text-fg" /></label><label class="grid gap-[.22rem] text-sm">{{ t('role_b') }} <input v-model="roleThere" class="min-h-11 rounded-lg border border-control-line bg-inset px-[.7rem] py-[.44rem] text-fg" /></label><button class="inline-flex min-h-[2.35rem] cursor-pointer items-center justify-center rounded-lg border border-line bg-paper px-[.65rem] py-[.44rem] text-fg hover:bg-accent-soft" :disabled="store.writing">{{ t('addLink') }}</button></form>
      </section>
      <p v-if="error" class="m-0 rounded-lg bg-danger p-[.65rem] break-words text-danger-text" role="alert">{{ error }}</p>
    </div>
  </details>
  <Dialog :open="!!modal" class="fixed inset-0 z-50 grid place-items-center p-4" @close="modal=undefined">
    <div class="absolute inset-0 bg-black/60" aria-hidden="true" />
    <DialogPanel class="relative grid max-h-[min(80vh,36rem)] w-full max-w-md gap-4 overflow-auto rounded-xl border border-line bg-paper p-[clamp(1rem,3vw,1.5rem)]">
      <DialogTitle class="m-0 text-lg font-semibold">{{ modal==='tags' ? t('addTag') : t('addValue') }}</DialogTitle>
      <div v-if="modal==='tags'" class="grid gap-2"><button v-for="r in availableTags" :key="String(r.id)" type="button" class="flex items-center gap-2 rounded-lg border border-line bg-paper px-3 py-2 text-left text-fg hover:bg-accent-soft" @click="addTag(String(r.id))"><span class="grid size-7 flex-none place-items-center rounded-md bg-accent-soft text-accent" aria-hidden="true">{{ r.icon || '•' }}</span><span>{{ r.name }}</span></button></div>
      <form v-else class="grid gap-3" @submit.prevent="setField"><fieldset class="grid gap-1"><legend class="text-sm">{{ t('custom_fields') }}</legend><div class="grid gap-2"><button v-for="r in rows('custom_fields').filter(r=>!values.some(v=>v.custom_field_id===r.id))" :key="String(r.id)" type="button" class="flex items-center gap-2 rounded-lg border px-3 py-2 text-left text-fg transition-colors" :class="field===String(r.id) ? 'border-accent bg-accent-soft' : 'border-line bg-paper hover:bg-accent-soft'" @click="field=String(r.id)"><span class="grid size-7 flex-none place-items-center rounded-md bg-accent-soft text-accent" aria-hidden="true">{{ r.icon || '•' }}</span><span>{{ r.name }}</span></button></div></fieldset><label class="grid gap-1 text-sm">{{ t('value') }} <input v-model="value" required class="min-h-11 rounded-lg border border-control-line bg-inset px-3 text-fg" /></label><button class="rounded-lg border border-accent bg-accent px-3 py-2 font-semibold text-accent-text hover:bg-accent-strong" :disabled="store.writing || !field">{{ t('addValue') }}</button></form>
    </DialogPanel>
  </Dialog>
</template>
