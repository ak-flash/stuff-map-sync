<script setup lang="ts">
import { computed, ref } from "vue";
import { t } from "./i18n";
import { live, remove, upsert, type Row, type Table } from "./inventory";
import { useInventory } from "./store";

const props=defineProps<{itemId:string}>();
const store=useInventory();
const tables=computed(()=>store.snapshot!.tables);
const rows = (table:Table) => live(tables.value[table]);
const tag=ref(""); const field=ref(""); const value=ref(""); const other=ref(""); const roleHere=ref(""); const roleThere=ref("");
const error=ref("");
const tags=computed(()=>rows("item_tags").filter(r=>r.item_id===props.itemId));
const values=computed(()=>rows("item_custom_fields").filter(r=>r.item_id===props.itemId));
const links=computed(()=>rows("item_relations").filter(r=>r.item_a_id===props.itemId || r.item_b_id===props.itemId));
function name(table:Table,id:Row[string]) { return rows(table).find(row=>row.id===id)?.name ?? id; }
const hasKey=(table:Table,a:string,b:string) => tables.value[table].find(r => table==="item_tags" ? r.item_id===a && r.tag_id===b : table==="item_custom_fields" ? r.item_id===a && r.custom_field_id===b : r.item_a_id===a && r.item_b_id===b);
async function run(action:()=>Promise<unknown>) { error.value=""; try { await action(); } catch(e) { error.value=(e as Error).message; } }
function addTag() { return run(async()=> { await store.push([upsert("item_tags",{item_id:props.itemId,tag_id:tag.value},hasKey("item_tags",props.itemId,tag.value))]); tag.value=""; }); }
function setField() { return run(async()=> { await store.push([upsert("item_custom_fields",{item_id:props.itemId,custom_field_id:field.value,value:value.value}, hasKey("item_custom_fields",props.itemId,field.value))]); field.value=""; value.value=""; }); }
function setLink() { return run(async()=> {
  const [a,b]=[props.itemId,other.value].sort(); const forward=a===props.itemId;
  await store.push([upsert("item_relations",{item_a_id:a,item_b_id:b,role_a:forward?roleHere.value:roleThere.value,role_b:forward?roleThere.value:roleHere.value},hasKey("item_relations",a,b))]);
  other.value=""; roleHere.value=roleThere.value="";
}); }
function drop(table:Table,row:Row) { return run(()=>store.push([remove(table,row)])); }
</script>

<template>
  <details class="subsection" open>
    <summary>{{ t('links') }}</summary>
    <ul class="compact-list"><li v-for="r in tags" :key="String(r.tag_id)">{{ name('tags',r.tag_id) }} <button type="button" :disabled="store.writing" @click="drop('item_tags',r)">{{ t('delete') }}</button></li></ul>
    <form class="actions" @submit.prevent="addTag"><label>{{ t('tags') }} <select v-model="tag" required><option value="">—</option><option v-for="r in rows('tags')" :key="String(r.id)" :value="r.id">{{ r.name }}</option></select></label><button :disabled="store.writing">{{ t('addTag') }}</button></form>
    <ul class="compact-list"><li v-for="r in values" :key="String(r.custom_field_id)">{{ name('custom_fields',r.custom_field_id) }}: {{ r.value }} <button type="button" :disabled="store.writing" @click="drop('item_custom_fields',r)">{{ t('delete') }}</button></li></ul>
    <form class="actions" @submit.prevent="setField"><label>{{ t('custom_fields') }} <select v-model="field" required><option value="">—</option><option v-for="r in rows('custom_fields')" :key="String(r.id)" :value="r.id">{{ r.name }}</option></select></label><label>{{ t('value') }} <input v-model="value" /></label><button :disabled="store.writing">{{ t('addValue') }}</button></form>
    <ul class="compact-list"><li v-for="r in links" :key="`${r.item_a_id}/${r.item_b_id}`">{{ name('items',r.item_a_id===itemId?r.item_b_id:r.item_a_id) }} · {{ r.role_a }} / {{ r.role_b }} <button type="button" :disabled="store.writing" @click="drop('item_relations',r)">{{ t('delete') }}</button></li></ul>
    <form class="actions" @submit.prevent="setLink"><label>{{ t('relatedItem') }} <select v-model="other" required><option value="">—</option><option v-for="r in rows('items').filter(r=>r.id!==itemId)" :key="String(r.id)" :value="r.id">{{ r.name }}</option></select></label><label>{{ t('role_a') }} <input v-model="roleHere" /></label><label>{{ t('role_b') }} <input v-model="roleThere" /></label><button :disabled="store.writing">{{ t('addLink') }}</button></form>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
  </details>
</template>
