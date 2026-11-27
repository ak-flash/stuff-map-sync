<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from "vue-router";
import { t, type Label } from "./i18n";
import { clean, deletionGroup, entryOrder, epoch, id, kinds, live, subcontainers, upsert, type Row, type Data, type Table } from "./inventory";
import { useInventory } from "./store";
import ConfirmAction from "./ConfirmAction.vue";
import PhotoPanel from "./PhotoPanel.vue";
import ItemLinks from "./ItemLinks.vue";

const { table, record } = defineProps<{table: "locations"|"zones"|"containers"|"items"|"tags"|"custom_fields"; record:string}>();
const store = useInventory();
const route = useRoute();
const router = useRouter();
const basis = store.snapshot!;
const original = basis.tables[table].find(r => r.id===record && !r.deleted_at);
const creating = record==="new";
const defaults = (): Data => {
  const data: Data = { id:id(), name:"" };
  if (table==="zones" || table==="locations") data.sort_order=0;
  if (table==="zones") Object.assign(data,{ location_id:String(route.query.location ?? ""), color:"#2196f3", is_favorite:0 });
  if (table==="containers") Object.assign(data,{ zone_id:String(route.query.zone ?? ""), parent_container_id:route.query.parent ? String(route.query.parent) : null, is_favorite:0 });
  if (table==="items") Object.assign(data,{ container_id:route.query.parent ? String(route.query.parent):null, location_id:route.query.location ? String(route.query.location):null, is_favorite:0 });
  return data;
};
const form = ref<Data>(original ? clean(original) : defaults());
const initial = JSON.stringify(form.value);
const saved = ref(false);
const dirty = computed(() => !saved.value && JSON.stringify(form.value)!==initial);
const busy = ref(false);
const error = ref("");
const subtree = table==="containers" && original ? subcontainers(basis.tables,original) : [];
const blockedParents = new Set([original?.id,...subtree.map(r=>r.id)]);
const latest = computed(() => store.snapshot?.tables[table].find(r=>r.id===record));
const stale = computed(() => basis.generation !== store.snapshot?.generation || Boolean(original && latest.value?.rev!==original.rev));

const fields: Record<typeof table, Label[]> = {
  locations:["description","sort_order"], zones:["location_id","color","sort_order","is_favorite"],
  containers:["zone_id","parent_container_id","additional_info","is_favorite"],
  items:["container_id","location_id","description","quantity","placement_note","barcode","expiry_date","expiry_type","notify_days_before","is_favorite"],
  tags:["icon","color"], custom_fields:["icon","color"],
};
const options: Partial<Record<Label,Table>> = {location_id:"locations",zone_id:"zones",container_id:"containers",parent_container_id:"containers"};
const textarea = new Set<Label>(["description","additional_info","placement_note"]);
const numeric = new Set<Label>(["sort_order","notify_days_before"]);
const date = computed(() => form.value.expiry_date ? new Date(Number(form.value.expiry_date)*1000).toISOString().slice(0,10) : "");
function choices(key:Label) {
  const target=options[key];
  if (!target) return [];
  return live(store.snapshot!.tables[target]).filter(r => key!=="parent_container_id" || (!r.is_default && r.zone_id===form.value.zone_id && !blockedParents.has(r.id))).sort(entryOrder);
}
function display(row: Row) { return row.is_default ? `${t('defaultContainer')} · ${store.snapshot?.tables.zones.find(z=> z.id===row.zone_id)?.name ?? ""}` : row.name; }
function select(key: Label,event: Event) {
  const value=(event.target as HTMLSelectElement).value;
  form.value[key] = value || null;
  if (key==="zone_id") form.value.parent_container_id=null;
  if (table==="items" && value) {
    if (key==="location_id") form.value.container_id=null;
    if (key==="container_id") form.value.location_id=null;
  }
}
function dateChanged(event:Event) {
  const value=(event.target as HTMLInputElement).value;
  form.value.expiry_date=value ? Date.parse(value)/1000 : null;
}
function getOut() { return !dirty.value || window.confirm(t('unsaved')); }
onBeforeRouteLeave(getOut);
onBeforeRouteUpdate(getOut);
function reload(event:BeforeUnloadEvent) { if (dirty.value) { event.preventDefault(); event.returnValue=""; } }
onMounted(() => window.addEventListener("beforeunload",reload));
onBeforeUnmount(() => window.removeEventListener("beforeunload",reload));

async function commit(deleting=false) {
  busy.value=true; error.value="";
  try {
    const data: Data={...form.value,name:String(form.value.name).trim()};
    if (!deleting && !data.name) throw new Error(t("name"));
    if (!deleting && table==="items" && !data.container_id && !data.location_id) throw new Error(t("location_id"));
    if (table==="items" || table==="locations") data.updated_at=epoch();
    const ops=deleting && original ? deletionGroup(basis.tables,[{table,row:original}]) : [upsert(table,data,original)];
    if (!deleting && table==="containers" && original && data.zone_id!==original.zone_id) {
      ops.push(...subtree.map(child=>upsert("containers",{id:child.id,zone_id:data.zone_id},child)));
    }
    const result=await store.push(ops, ops.length>1, basis);
    saved.value=true;
    await router.push(result.conflicts.length ? "/admin/conflicts" : table==="tags" || table==="custom_fields" ? `/records/${table}` : "/inventory");
  } catch (e) { error.value=(e as Error).message; }
  finally { busy.value=false; }
}
</script>

<template>
  <section class="panel min-w-0">
    <div class="section-title"><h2>{{ creating ? `+ ${t(table)}` : form.name || t(table) }}</h2>
      <RouterLink class="button" :to="table==='tags' || table==='custom_fields' ? `/records/${table}` : '/inventory'">{{ t('stopEditing') }}</RouterLink>
    </div>
    <p v-if="!original && !creating" role="status">{{ t('missing') }}</p>
    <template v-else>
      <p v-if="stale" role="status" class="notice">{{ t('changed') }}</p>
      <form class="form-grid" @submit.prevent="commit()">
        <label>{{ t('name') }}<input v-model="form.name" required maxlength="500" /></label>
        <label v-for="key in fields[table]" :key="key" :class="{check:key==='is_favorite'}">
          {{ t(key) }}
          <select v-if="options[key]" :value="form[key] ?? ''" :required="key==='zone_id' || (table==='zones' && key==='location_id')" @change="select(key,$event)">
            <option value="">—</option><option v-for="row in choices(key)" :key="String(row.id)" :value="row.id">{{ display(row) }}</option>
          </select>
          <textarea v-else-if="textarea.has(key)" v-model="form[key]" rows="2" />
          <input v-else-if="numeric.has(key)" type="number" :value="form[key] ?? ''" @input="form[key]=($event.target as HTMLInputElement).value==='' ? (key==='sort_order' ? 0 : null) : ($event.target as HTMLInputElement).valueAsNumber" />
          <input v-else-if="key==='is_favorite'" type="checkbox" :checked="form[key]===1" @change="form[key]=($event.target as HTMLInputElement).checked ? 1 : 0" />
          <input v-else-if="key==='expiry_date'" :value="date" type="date" @change="dateChanged" />
          <select v-else-if="key==='expiry_type'" :value="form[key] ?? ''" @change="select(key,$event)"><option value="">—</option><option value="expiration">{{ t('expiration') }}</option><option value="warranty">{{ t('warranty') }}</option></select>
          <input v-else v-model="form[key]" />
        </label>
        <div class="actions col-span-full">
          <button class="primary" :disabled="busy || !!store.error">{{ t('save') }}</button>
          <ConfirmAction v-if="!creating" :label="t('delete')" :message="t('deleteConfirm')" :disabled="busy || !!store.error" @action="commit(true)" />
        </div>
      </form>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <template v-if="original">
        <div class="actions my-4">
          <RouterLink v-if="table==='locations'" class="button" :to="{path:'/inventory/zones/new',query:{location:record}}">+ {{ t('zones') }}</RouterLink>
          <RouterLink v-if="table==='zones' || table==='containers'" class="button" :to="{path:'/inventory/containers/new',query:{zone:table==='zones'?record:String(original.zone_id),parent:table==='containers'?record:undefined}}">+ {{ t('containers') }}</RouterLink>
          <RouterLink v-if="table==='locations' || table==='containers'" class="button" :to="{path:'/inventory/items/new',query:{[table==='locations'?'location':'parent']:record}}">+ {{ t('items') }}</RouterLink>
        </div>
        <ItemLinks v-if="table==='items'" :item-id="record" />
        <PhotoPanel v-if="table in kinds" :entity-type="kinds[table as keyof typeof kinds]" :entity-id="record" />
      </template>
    </template>
  </section>
</template>
