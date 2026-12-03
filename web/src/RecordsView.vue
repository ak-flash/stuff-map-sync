<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { Box, Layers, MapPin, Package, Search, Trash2 } from "lucide-vue-next";
import { language, t } from "./i18n";
import { api, purgeTrash } from "./api";
import { clean, deletionGroup, entryOrder, inventory, upsert, type Entity, type Row, type Table } from "./inventory";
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
  if (group==="search") return [];
  const all: {table:Table;row:Row}[]= (group==="tags" || group==="custom_fields" ? [group] as Table[] : inventory).flatMap(table=>tables.value[table].map(row=>({table,row})));
  if (group==="trash") {
    const deleted=all.filter(({row})=>row.deleted_at);
    const roots=new Map<Row[string],typeof all[number]>();
    for (const entry of deleted.sort((a,b)=>inventory.indexOf(a.table as Entity)-inventory.indexOf(b.table as Entity))) roots.set(entry.row.delete_batch_id || key(entry.table,entry.row),roots.get(entry.row.delete_batch_id || key(entry.table,entry.row)) ?? entry);
    return [...roots.values()];
  }
  const list=all.filter(({row})=>!row.deleted_at);
  if (group==="favorites") return list.filter(({row})=>row.is_favorite).sort((a,b)=>entryOrder(a.row,b.row));
  return list.sort((a,b)=>entryOrder(a.row,b.row));
});
const isCatalog=computed(()=>section.value==="tags"||section.value==="custom_fields");
const catalog=computed(()=>matches.value.filter(({row})=>!row.deleted_at));
const usage=computed(()=>{
  const counts=new Map<string,number>();
  if (!isCatalog.value) return counts;
  const items=new Set(tables.value.items.filter(row=>!row.deleted_at).map(row=>String(row.id)));
  const field=section.value==="tags" ? "tag_id" : "custom_field_id";
  const rows=section.value==="tags" ? tables.value.item_tags : tables.value.item_custom_fields;
  for (const row of rows) {
    if (row.deleted_at || !items.has(String(row.item_id))) continue;
    if (section.value==="custom_fields" && !String(row.value ?? "").trim()) continue;
    const id=String(row[field]);
    counts.set(id,(counts.get(id) ?? 0)+1);
  }
  return counts;
});
const usageText=(row:Row)=>{
  const count=usage.value.get(String(row.id)) ?? 0;
  return count ? `${t('usedCount')}: ${count}` : t('notUsed');
};
type SearchHit = { id: string; name: string; place: string; quantity?: number };
type SearchReply = { containers: SearchHit[]; items: SearchHit[]; has_more: { containers: boolean; items: boolean } };
const searchIcons = { containers: Box, items: Package } as const;
const hits = ref<SearchReply>({ containers: [], items: [], has_more: { containers: false, items: false } });
const searchLimit = ref(50);
const searching = ref(false);
const searchError = ref("");
const hasQuery = computed(() => section.value !== "search" || term.value.trim().length > 0);
const searchGroups = computed(() => (["containers", "items"] as const)
  .filter(table => hits.value[table].length)
  .map(table => ({ table, entries: hits.value[table], more: hits.value.has_more[table] })));
let searchSeq = 0;
let searchTimer: ReturnType<typeof setTimeout> | undefined;
async function runSearch() {
  const query = term.value.trim();
  const seq = ++searchSeq;
  if (!query) {
    hits.value = { containers: [], items: [], has_more: { containers: false, items: false } };
    searching.value = false; searchError.value = "";
    return;
  }
  searching.value = true; searchError.value = "";
  try {
    const params = new URLSearchParams({ q: query, limit: String(searchLimit.value) });
    const reply: SearchReply = await (await api(`/search?${params}`, store.token)).json();
    if (seq === searchSeq) hits.value = reply;
  } catch (e) {
    if (seq === searchSeq) searchError.value = (e as Error).message;
  } finally {
    if (seq === searchSeq) searching.value = false;
  }
}
watch([term, searchLimit], () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(runSearch, 250);
});
watch(section, () => { searchLimit.value = 50; });
const selection = () => checked.value.map(entry => {
  const slash = entry.indexOf("/");
  const table = entry.slice(0, slash) as Table;
  const row = tables.value[table].find(candidate => String(candidate.id) === entry.slice(slash + 1));
  return row ? { table, row } : undefined;
}).filter((entry): entry is { table: Table; row: Row } => !!entry);
async function act(restoring:boolean) {
  busy.value=true; error.value="";
  try {
    const selected = selection();
    const groups=new Set(selected.map(e=>e.row.delete_batch_id || key(e.table,e.row)));
    const ops=restoring ? inventory.flatMap(table=>tables.value[table].filter(row=>row.deleted_at && groups.has(row.delete_batch_id || key(table,row))).map(row=>upsert(table,clean(row),row))) : deletionGroup(tables.value,selected);
    await store.push(ops,true); checked.value=[];
    if (section.value==="search") await runSearch();
  } catch(e) { error.value=(e as Error).message; }
  finally { busy.value=false; }
}
async function restoreRow(table:Table,row:Row) {
  busy.value=true; error.value="";
  try {
    const group=row.delete_batch_id || key(table,row);
    const ops=inventory.flatMap(name=>tables.value[name].filter(candidate=>candidate.deleted_at && (candidate.delete_batch_id || key(name,candidate))===group).map(candidate=>upsert(name,clean(candidate),candidate)));
    await store.push(ops,true);
    checked.value=checked.value.filter(entry=>entry!==key(table,row));
  } catch(e) { error.value=(e as Error).message; }
  finally { busy.value=false; }
}
async function purge(rows?: { table: Table; row: Row }[]) {
  busy.value=true; error.value="";
  try {
    await purgeTrash(store.token, rows ? { rows: rows.map(({table,row})=>({ table, id: String(row.id) })) } : { all: true });
    checked.value=[];
    store.flash(t('trashCleared'));
    await store.refresh();
  } catch(e) { error.value=(e as Error).message; }
  finally { busy.value=false; }
}
const trashOrder = ["locations", "zones", "containers", "items"] as const;
const trashIcons = { locations: MapPin, zones: Layers, containers: Box, items: Package } as const;
const trashCounts = computed(() => {
  const counts = new Map<string, number>();
  for (const table of inventory) for (const row of tables.value[table]) {
    if (!row.deleted_at) continue;
    const id = String(row.delete_batch_id || key(table as Table, row));
    counts.set(id, (counts.get(id) ?? 0) + 1);
  }
  return counts;
});
const trashGroups = computed(() => trashOrder
  .map(table => ({
    table,
    entries: matches.value.filter(entry => entry.table === table).map(entry => ({
      ...entry,
      count: trashCounts.value.get(String(entry.row.delete_batch_id || key(entry.table, entry.row))) ?? 1,
    })),
  }))
  .filter(group => group.entries.length));
const rowName = (row: Row) => {
  const zone = tables.value.zones.find(candidate => candidate.id === row.zone_id)?.name;
  if (row.is_default || row.name === "__zone_default__") return zone || t("defaultContainer");
  return String(row.name || row.id);
};
const deletedAt = (value: Row[string]) => {
  const seconds = Number(value || 0);
  return seconds ? new Date(seconds * 1000).toLocaleString(language.value === 'ru' ? 'ru-RU' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short' }) : "";
};
const trashKeys = computed(() => matches.value.map(({table,row}) => key(table,row)));
const allSelected = computed(() => trashKeys.value.length > 0 && trashKeys.value.every(entry => checked.value.includes(entry)));
const groupKeys = (table: Entity) => matches.value.filter(entry => entry.table === table).map(entry => key(entry.table, entry.row));
const groupSelected = (table: Entity) => {
  const keys = groupKeys(table);
  return keys.length > 0 && keys.every(entry => checked.value.includes(entry));
};
function toggleAll(on: boolean) { checked.value = on ? [...trashKeys.value] : []; }
function toggleGroup(table: Entity, on: boolean) {
  const keys = groupKeys(table);
  checked.value = on ? [...new Set([...checked.value, ...keys])] : checked.value.filter(entry => !keys.includes(entry));
}
</script>

<template>
  <section class="min-w-0 rounded-[.85rem] border border-line bg-paper p-[clamp(.8rem,2vw,1.4rem)]">
    <template v-if="isCatalog">
      <header class="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div class="grid gap-1">
          <h1 class="m-0 text-[1.35rem] font-bold">{{ t(section) }}</h1>
          <p class="m-0 text-muted">{{ t(section==='tags' ? 'tagsHint' : 'fieldsHint') }}</p>
        </div>
        <RouterLink class="inline-flex min-h-[2.35rem] w-fit items-center justify-center gap-[.4rem] rounded-lg border border-accent bg-accent px-[.65rem] py-[.44rem] font-semibold text-accent-text transition-colors hover:bg-accent/90" :to="{query:{edit:'new'}}">+ {{ t(section==='tags' ? 'newTag' : 'newField') }}</RouterLink>
      </header>
      <div class="grid grid-cols-1 items-start gap-4 md:grid-cols-[minmax(14rem,1fr)_minmax(0,2.2fr)]">
        <div class="min-w-0">
          <p v-if="!catalog.length" class="m-0 grid gap-3 rounded-lg border border-dashed border-line p-3">
            <span class="text-muted">{{ t(section==='tags' ? 'tagsEmpty' : 'fieldsEmpty') }}</span>
            <RouterLink class="inline-flex min-h-[2.35rem] w-fit items-center justify-center gap-[.4rem] rounded-lg border border-line bg-paper px-[.65rem] py-[.44rem] text-fg no-underline transition-colors hover:bg-accent-soft" :to="{query:{edit:'new'}}">{{ t('add') }}</RouterLink>
          </p>
          <ul v-else class="m-0 grid list-none gap-2 p-0">
            <li v-for="{table,row} in catalog" :key="key(table,row)">
              <RouterLink
                class="flex min-h-[3.4rem] items-center gap-3 rounded-[.7rem] border border-line border-l-4 px-3 py-2 no-underline transition-colors"
                :class="editor===String(row.id) ? 'bg-accent-soft' : 'bg-paper hover:bg-bg'"
                :style="{'--tone': String(row.color || 'var(--accent)'), borderLeftColor: 'var(--tone)'}"
                :to="{query:{edit:String(row.id)}}"
              >
                <span class="grid size-9 flex-none place-items-center rounded-lg bg-accent-soft text-accent" aria-hidden="true">{{ row.icon || '•' }}</span>
                <span class="grid min-w-0 gap-[.1rem]">
                  <span class="truncate font-semibold text-fg">{{ row.name || row.id }}</span>
                  <span class="truncate text-sm text-muted">{{ usageText(row) }}</span>
                </span>
              </RouterLink>
            </li>
          </ul>
        </div>
        <div class="min-w-0">
          <EntityEditor
            v-if="editor"
            :key="`${section}/${editor}`"
            :table="section==='custom_fields' ? 'custom_fields' : 'tags'"
            :record="editor"
          />
          <p v-else class="m-0 rounded-lg border border-dashed border-line p-4 text-muted">{{ t(section==='tags' ? 'selectTagHint' : 'selectFieldHint') }}</p>
        </div>
      </div>
    </template>
    <template v-else>
      <div class="mb-[.9rem] flex flex-wrap items-center justify-between gap-[.65rem]">
        <h1 class="m-0 flex items-center gap-2 text-[1.35rem] font-bold">
          {{ t(section) }}
          <span v-if="section==='trash' && matches.length" class="grid min-h-6 min-w-6 place-items-center rounded-full bg-accent-soft px-2 text-sm font-bold text-accent">{{ matches.length }}</span>
        </h1>
        <ConfirmAction v-if="section==='trash'" destructive :label="t('clearTrash')" :message="t('clearTrashConfirm')" :disabled="busy || !matches.length" @action="purge()" />
      </div>
    <label v-if="section==='search'" class="mb-3 grid gap-[.22rem]">
      <span class="relative block">
        <Search class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" :size="20" aria-hidden="true" />
        <input v-model="term" type="search" class="w-full min-h-11 rounded-lg border border-control-line bg-inset py-[.55rem] pl-10 pr-3 text-fg transition-colors hover:border-accent/55 focus:border-accent" :placeholder="t('searchLabel')" :aria-label="t('searchLabel')" />
      </span>
    </label>
    <div v-if="section!=='search'" class="mb-3 flex flex-wrap items-center gap-[.55rem]">
      <label v-if="section==='trash' && matches.length" class="inline-flex cursor-pointer items-center gap-[.45rem] text-sm">
        <input type="checkbox" class="size-[1.05rem] accent-accent" :checked="allSelected" @change="toggleAll(($event.target as HTMLInputElement).checked)" />
        {{ t('selectAll') }}
      </label>
      <span class="text-muted">{{ t('selected') }}: {{ checked.length }}</span>
      <template v-if="section==='trash'">
        <ConfirmAction :label="t('restoreSelected')" :message="t('restoreConfirm')" :disabled="busy || !checked.length" @action="act(true)" />
        <ConfirmAction destructive :label="t('deleteSelected')" :message="t('deleteSelectedConfirm')" :disabled="busy || !checked.length" @action="purge(selection())" />
      </template>
      <ConfirmAction v-else :label="t('delete')" :message="t('deleteConfirm')" :disabled="busy || !checked.length" @action="act(false)" />
    </div>
    <template v-if="section==='search'">
      <p v-if="!hasQuery" class="m-0 text-muted">{{ t('searchHint') }}</p>
      <template v-else>
        <p v-if="searching && !searchGroups.length" class="m-0 text-muted">{{ t('searching') }}</p>
        <p v-else-if="!searchGroups.length" class="m-0 text-muted">{{ t('nothingFound') }}</p>
        <div v-for="group in searchGroups" :key="group.table" class="mb-5 grid gap-2">
          <h2 class="m-0 flex flex-wrap items-center gap-2 text-[1.05rem] font-semibold">
            <component :is="searchIcons[group.table]" :size="20" aria-hidden="true" />
            {{ t(group.table) }}
            <span class="grid min-h-6 min-w-6 place-items-center rounded-full bg-accent-soft px-2 text-sm font-bold text-accent">{{ group.entries.length }}</span>
          </h2>
          <ul class="m-0 grid list-none gap-2 p-0">
            <li v-for="hit in group.entries" :key="hit.id" class="rounded-lg border border-line bg-paper">
              <RouterLink class="flex min-h-[3.25rem] w-full items-center gap-[.55rem] px-3 py-2 text-fg no-underline transition-colors hover:bg-accent-soft focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-accent" :to="`/inventory/${group.table}/${encodeURIComponent(hit.id)}`">
                <span class="grid min-w-0 flex-1 gap-[.1rem]">
                  <span class="truncate font-semibold">{{ hit.name }}</span>
                  <span v-if="hit.place" class="truncate text-sm text-muted">{{ hit.place }}</span>
                </span>
                <span v-if="group.table==='items' && Number(hit.quantity)>0" class="rounded-full bg-accent-soft px-2 py-[.1rem] text-sm text-accent">×{{ Number(hit.quantity) }}</span>
              </RouterLink>
            </li>
          </ul>
          <button v-if="group.more" type="button" class="inline-flex min-h-[2.35rem] w-fit cursor-pointer items-center justify-center gap-[.4rem] rounded-lg border border-line bg-paper px-[.65rem] py-[.44rem] text-fg transition-colors hover:bg-accent-soft" @click="searchLimit += 50">{{ t('showMore') }}</button>
        </div>
        <p v-if="searchError" class="m-0 rounded-lg bg-danger p-[.65rem] break-words text-danger-text" role="alert">{{ searchError }}</p>
      </template>
    </template>
    <template v-else>
      <div v-if="section==='trash'">
        <div v-if="!matches.length" class="grid justify-items-center gap-2 rounded-xl border border-dashed border-line px-4 py-10 text-center">
          <Trash2 :size="34" class="text-muted" aria-hidden="true" />
          <p class="m-0 font-semibold">{{ t('trashEmpty') }}</p>
          <p class="m-0 max-w-md text-sm text-muted">{{ t('trashHint') }}</p>
        </div>
        <div v-for="group in trashGroups" :key="group.table" class="mb-5 grid gap-2">
          <h2 class="m-0 flex flex-wrap items-center gap-2 text-[1.05rem] font-semibold">
            <component :is="trashIcons[group.table]" :size="20" aria-hidden="true" />
            {{ t(group.table) }}
            <span class="grid min-h-6 min-w-6 place-items-center rounded-full bg-accent-soft px-2 text-sm font-bold text-accent">{{ group.entries.length }}</span>
            <label class="ml-auto inline-flex cursor-pointer items-center gap-[.45rem] text-sm font-normal text-muted">
              <input type="checkbox" class="size-[1.05rem] accent-accent" :checked="groupSelected(group.table)" @change="toggleGroup(group.table, ($event.target as HTMLInputElement).checked)" />
              {{ t('selectAll') }}
            </label>
          </h2>
          <ul class="m-0 grid list-none gap-2 p-0">
            <li v-for="entry in group.entries" :key="key(entry.table,entry.row)"
              class="flex flex-wrap items-center gap-[.6rem] rounded-xl border px-3 py-2 transition-colors"
              :class="checked.includes(key(entry.table,entry.row)) ? 'border-accent bg-accent-soft' : 'border-line bg-paper hover:bg-bg'">
              <label class="flex min-w-0 flex-1 cursor-pointer items-center gap-[.6rem]">
                <input v-model="checked" type="checkbox" :value="key(entry.table,entry.row)" class="size-[1.05rem] flex-none accent-accent" />
                <span class="grid min-w-0 gap-[.15rem]">
                  <span class="truncate font-semibold">{{ rowName(entry.row) }}</span>
                  <span class="truncate text-sm text-muted">
                    {{ t('deletedAt') }} · {{ deletedAt(entry.row.deleted_at) }}<template v-if="entry.count>1"> · {{ t('batchRows') }}: {{ entry.count }}</template>
                  </span>
                </span>
              </label>
              <div class="ml-auto flex flex-wrap items-center gap-[.4rem]">
                <ConfirmAction :label="t('restore')" :message="t('restoreConfirm')" :disabled="busy" @action="restoreRow(entry.table,entry.row)" />
                <ConfirmAction destructive :label="t('delete')" :message="t('deleteForeverConfirm')" :disabled="busy" @action="purge([{table:entry.table,row:entry.row}])" />
              </div>
            </li>
          </ul>
        </div>
      </div>
      <template v-else>
        <p v-if="!matches.length" class="m-0 text-muted">{{ t('empty') }}</p>
        <ul class="m-0 grid list-none gap-2 p-0">
          <li v-for="{table,row} in matches" :key="key(table,row)"
            class="flex flex-wrap items-center gap-[.6rem] rounded-xl border px-3 py-2 transition-colors"
            :class="checked.includes(key(table,row)) ? 'border-accent bg-accent-soft' : 'border-line bg-paper hover:bg-bg'">
            <label class="flex min-w-0 flex-1 cursor-pointer items-center gap-[.6rem]">
              <input v-model="checked" type="checkbox" :value="key(table,row)" class="size-[1.05rem] flex-none accent-accent" />
              <span class="flex-none rounded-full border border-line px-[.55rem] py-[.12rem] text-[.72rem] font-[650] uppercase tracking-[.06em] text-muted">{{ t(table) }}</span>
              <span class="truncate font-semibold">{{ rowName(row) }}</span>
            </label>
            <RouterLink class="inline-flex min-h-[2.35rem] w-fit items-center justify-center gap-[.4rem] rounded-lg border border-line bg-paper px-[.65rem] py-[.44rem] text-fg no-underline transition-colors hover:bg-accent-soft" :to="`/inventory/${table}/${encodeURIComponent(String(row.id))}`">{{ t('edit') }}</RouterLink>
          </li>
        </ul>
      </template>
    </template>
    </template>
    <p v-if="error" class="m-0 rounded-lg bg-danger p-[.65rem] break-words text-danger-text" role="alert">{{ error }}</p>
  </section>
</template>
