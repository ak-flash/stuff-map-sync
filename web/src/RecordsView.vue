<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { t } from "./i18n";
import { clean, deletionGroup, entryOrder, inventory, live, upsert, type Entity, type Row, type Table } from "./inventory";
import { useInventory } from "./store";
import EntityEditor from "./EntityEditor.vue";
import ConfirmAction from "./ConfirmAction.vue";

const route=useRoute(); const store=useInventory();
const section=computed(()=>route.params.section as "search"|"favorites"|"trash"|"tags"|"custom_fields");
const editor=computed(()=>typeof route.query.edit==="string" ? route.query.edit : undefined);
const term=ref(""); const checked=ref<string[]>([]); const busy=ref(false); const error=ref("");
watch(section,()=>{ term.value=""; checked.value=[]; error.value=""; });
const key=(table:Table,row:Row)=>`${table}/${row.id}`;
const tables=computed(()=>store.snapshot!.tables);
const matches=computed(()=> {
  const group=section.value;
  const all: {table:Table;row:Row}[]= (group==="tags" || group==="custom_fields" ? [group] as Table[] : inventory).flatMap(table=>tables.value[table].map(row=>({table,row})));
  if (group==="trash") {
    const deleted=all.filter(({row})=>row.deleted_at);
    const roots=new Map<Row[string],typeof all[number]>();
    for (const entry of deleted.sort((a,b)=>inventory.indexOf(a.table as Entity)-inventory.indexOf(b.table as Entity))) roots.set(entry.row.delete_batch_id || key(entry.table,entry.row),roots.get(entry.row.delete_batch_id || key(entry.table,entry.row)) ?? entry);
    return [...roots.values()];
  }
  const list=all.filter(({row})=>!row.deleted_at);
  if (group==="favorites") return list.filter(({row})=>row.is_favorite).sort((a,b)=>entryOrder(a.row,b.row));
  if (group!=="search" || !term.value.trim()) return list.sort((a,b)=>entryOrder(a.row,b.row));
  const q=term.value.trim().toLocaleLowerCase();
  const tagNames=new Map(tables.value.tags.map(r=>[r.id,r.name])); const fieldNames=new Map(tables.value.custom_fields.map(r=>[r.id,r.name]));
  const extras=new Map<Row[string],string>();
  for(const e of live(tables.value.item_tags)) extras.set(e.item_id,`${extras.get(e.item_id)??''} ${tagNames.get(e.tag_id)??''}`);
  for(const e of live(tables.value.item_custom_fields)) extras.set(e.item_id,`${extras.get(e.item_id)??''} ${fieldNames.get(e.custom_field_id)??''} ${e.value??''}`);
  return list.filter(({row,table})=>[row.name,row.description,row.additional_info,row.placement_note,row.barcode,table==="items"?extras.get(row.id):""].join(" ").toLocaleLowerCase().includes(q));
});
async function act(restoring:boolean) {
  busy.value=true; error.value="";
  try {
    const selection=matches.value.filter(e=>checked.value.includes(key(e.table,e.row)));
    const groups=new Set(selection.map(e=>e.row.delete_batch_id || key(e.table,e.row)));
    const ops=restoring ? inventory.flatMap(table=>tables.value[table].filter(row=>row.deleted_at && groups.has(row.delete_batch_id || key(table,row))).map(row=>upsert(table,clean(row),row))) : deletionGroup(tables.value,selection);
    await store.push(ops,true); checked.value=[];
  } catch(e) { error.value=(e as Error).message; }
  finally { busy.value=false; }
}
</script>

<template>
  <section class="panel">
    <div class="section-title"><h1>{{ t(section) }}</h1><RouterLink v-if="section==='tags'||section==='custom_fields'" class="button" :to="{query:{edit:'new'}}">+ {{ t('add') }}</RouterLink></div>
    <label v-if="section==='search'">{{ t('searchLabel') }} <input v-model="term" type="search" class="mb-3" /></label>
    <div class="actions mb-3"><span>{{ t('selected') }}: {{ checked.length }}</span>
      <ConfirmAction v-if="section==='trash'" :label="t('restore')" :message="t('restoreConfirm')" :disabled="busy || !checked.length" @action="act(true)" />
      <ConfirmAction v-else :label="t('delete')" :message="t('deleteConfirm')" :disabled="busy || !checked.length" @action="act(false)" />
    </div>
    <p v-if="!matches.length" class="muted">{{ t('empty') }}</p>
    <ul class="record-list">
      <li v-for="{table,row} in matches" :key="key(table,row)">
        <label class="check"><input v-model="checked" type="checkbox" :value="key(table,row)" />{{ row.name ?? row.id }}</label>
        <span class="muted">{{ t(table) }}</span>
        <RouterLink v-if="section!=='trash'" class="button" :to="table==='tags'||table==='custom_fields'?{query:{edit:String(row.id)}}:`/inventory/${table}/${encodeURIComponent(String(row.id))}`">{{ t('edit') }}</RouterLink>
      </li>
    </ul>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
  </section>
  <EntityEditor v-if="editor && (section==='tags'||section==='custom_fields')" :key="`${section}/${editor}`" class="mt-4" :table="section" :record="editor" />
</template>
