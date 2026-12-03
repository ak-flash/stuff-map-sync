<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from "vue-router";
import { Box, CalendarDays, CircleCheck, Folder, MapPin, Package, Save, SlidersHorizontal, Star, Tag, X } from "lucide-vue-next";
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
const initial = ref(JSON.stringify(form.value));
const dirty = computed(() => JSON.stringify(form.value)!==initial.value);
let baseline = original;
const loadedRev = ref(original?.rev ?? 0);
const busy = ref<'saving' | 'deleting'>();
const locked = computed(() => Boolean(busy.value || store.writing || store.error));
const error = ref("");
const editorForm = ref<HTMLFormElement>();
const invalidField = ref<'name' | 'location_id'>();
const subtree = table==="containers" && original ? subcontainers(basis.tables,original) : [];
const blockedParents = new Set([original?.id,...subtree.map(r=>r.id)]);
const latest = computed(() => store.snapshot?.tables[table].find(r=>r.id===record));
const stale = computed(() => basis.generation !== store.snapshot?.generation || Boolean(original && latest.value?.rev!==loadedRev.value));

const icons = { locations: MapPin, zones: Folder, containers: Box, items: Package, tags: Tag, custom_fields: SlidersHorizontal };
const typeTitles: Record<typeof table, Label> = { locations: 'locationTitle', zones: 'zoneTitle', containers: 'containerTitle', items: 'itemTitle', tags: 'tagTitle', custom_fields: 'fieldTitle' };
const newTitles: Record<typeof table, Label> = { locations: 'newLocation', zones: 'newZone', containers: 'newContainer', items: 'newItem', tags: 'newTag', custom_fields: 'newField' };
const sections: Record<typeof table, { title?: 'placement' | 'datesReminders'; fields: Label[] }[]> = {
  locations: [{ fields: ['name', 'description', 'sort_order'] }],
  zones: [{ fields: ['name', 'color', 'sort_order'] }, { title: 'placement', fields: ['location_id'] }],
  containers: [{ fields: ['name', 'additional_info'] }, { title: 'placement', fields: ['zone_id', 'parent_container_id'] }],
  items: [
    { fields: ['name', 'description', 'quantity', 'barcode'] },
    { title: 'placement', fields: ['location_id', 'container_id', 'placement_note'] },
    { title: 'datesReminders', fields: ['expiry_type', 'expiry_date', 'notify_days_before'] },
  ],
  tags: [{ fields: ['name', 'icon', 'color'] }],
  custom_fields: [{ fields: ['name', 'icon', 'color'] }],
};
const options: Partial<Record<Label,Table>> = {location_id:"locations",zone_id:"zones",container_id:"containers",parent_container_id:"containers"};
const textarea = new Set<Label>(["description","additional_info","placement_note"]);
const numeric = new Set<Label>(["sort_order","notify_days_before"]);
const date = computed(() => form.value.expiry_date ? new Date(Number(form.value.expiry_date)*1000).toISOString().slice(0,10) : "");
const pickerColor = computed(() => /^#[\da-f]{6}$/i.test(String(form.value.color)) ? String(form.value.color) : '#2196f3');
const supportsFavorites = computed(() => Object.prototype.hasOwnProperty.call(form.value, 'is_favorite'));
const favoriteLabel = computed(() => t(form.value.is_favorite === 1 ? 'removeFromFavorites' : 'addToFavorites'));
function toggleFavorite() {
  if (supportsFavorites.value) form.value.is_favorite = form.value.is_favorite === 1 ? 0 : 1;
}
function required(key: Label) { return key === 'name' || key === 'zone_id' || (key === 'location_id' && table === 'zones'); }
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
  if (table==="items" && value && (key==="location_id" || key==="container_id")) {
    form.value[key==="location_id" ? "container_id" : "location_id"]=null;
    if (invalidField.value==="location_id") invalidField.value=undefined;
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
  if (locked.value) return;
  error.value="";
  const data: Data={...form.value,name:String(form.value.name).trim()};
  if (!deleting) {
    const invalid = !data.name ? 'name' : table==='items' && !data.container_id && !data.location_id ? 'location_id' : undefined;
    invalidField.value = invalid;
    if (invalid) {
      await nextTick();
      const field = editorForm.value?.elements.namedItem(invalid);
      if (field instanceof HTMLElement) field.focus();
      return;
    }
  }
  busy.value=deleting ? 'deleting' : 'saving';
  try {
    if (table==="items" || table==="locations") data.updated_at=epoch();
    const current = store.snapshot!;
    const ops=deleting && baseline ? deletionGroup(current.tables,[{table,row:baseline}]) : [upsert(table,data,baseline)];
    if (!deleting && table==="containers" && baseline && data.zone_id!==baseline.zone_id) {
      ops.push(...subtree.map(child=>upsert("containers",{id:child.id,zone_id:data.zone_id},child)));
    }
    const result=await store.push(ops, ops.length>1, current);
    if (result.conflicts.length) {
      initial.value=JSON.stringify(form.value);
      await router.push("/admin/conflicts");
      return;
    }
    if (deleting) { await router.push(table==="tags" || table==="custom_fields" ? `/records/${table}` : "/inventory"); return; }
    await store.refresh();
    const fresh=store.snapshot?.tables[table].find(r=>r.id===data.id && !r.deleted_at);
    if (fresh) {
      baseline=fresh;
      loadedRev.value=fresh.rev;
      form.value=clean(fresh);
    }
    initial.value=JSON.stringify(form.value);
    store.flash(t('saved'));
    if (creating) {
      await router.replace(table==="tags" || table==="custom_fields"
        ? { path:`/records/${table}`, query:{ edit:String(data.id) } }
        : `/inventory/${table}/${encodeURIComponent(String(data.id))}`);
    }
  } catch (e) { error.value=(e as Error).message; }
  finally { busy.value=undefined; }
}
</script>

<template>
  <section class="min-w-0 overflow-clip rounded-[.85rem] border border-line bg-paper [container-type:inline-size]" aria-labelledby="editor-title">
    <div class="grid grid-cols-1 gap-5 p-[clamp(.8rem,2vw,1.4rem)]">
      <header class="flex items-center gap-[.8rem] border-b border-line pb-4">
        <span class="grid size-11 flex-none place-items-center rounded-xl bg-accent-soft text-accent" aria-hidden="true"><component :is="icons[table]" :size="22" /></span>
        <h2 id="editor-title" class="m-0 min-w-0 flex-1 break-words text-[clamp(1.25rem,4cqi,1.65rem)] font-bold leading-tight">{{ t(creating ? newTitles[table] : typeTitles[table]) }}</h2>
        <button
          v-if="supportsFavorites"
          type="button"
          class="editor-favorite-toggle grid size-11 flex-none cursor-pointer place-items-center rounded-[.55rem] border border-transparent bg-transparent p-0 text-muted hover:bg-accent-soft hover:text-accent"
          :class="form.is_favorite === 1 ? 'bg-accent-soft text-accent' : ''"
          :aria-label="favoriteLabel"
          :title="favoriteLabel"
          :aria-pressed="form.is_favorite === 1 ? 'true' : 'false'"
          @click="toggleFavorite"
        >
          <Star :size="19" :fill="form.is_favorite === 1 ? 'currentColor' : 'none'" aria-hidden="true" />
        </button>
        <RouterLink class="grid size-11 flex-none place-items-center rounded-[.55rem] text-muted hover:bg-accent-soft hover:text-accent" :aria-label="t('stopEditing')" :title="t('stopEditing')" :to="table==='tags' || table==='custom_fields' ? `/records/${table}` : '/inventory'"><X :size="19" aria-hidden="true" /></RouterLink>
      </header>
      <p v-if="!original && !creating" role="status">{{ t('missing') }}</p>
      <template v-else>
        <p v-if="stale" role="status" class="rounded-lg bg-notice px-[.65rem] py-[.65rem] break-words text-message">{{ t('changed') }}</p>
        <form id="editor-form" ref="editorForm" class="grid gap-5" @submit.prevent="commit()">
          <div v-for="section in sections[table]" :key="section.title ?? 'main'" class="grid min-w-0 gap-[.65rem] [&:not(:first-child)]:border-t [&:not(:first-child)]:border-line [&:not(:first-child)]:pt-5" :role="section.title ? 'group' : undefined" :aria-labelledby="section.title">
            <h3 v-if="section.title" :id="section.title" class="m-0 flex items-center gap-2 [&_svg]:flex-none [&_svg]:text-accent">
              <component :is="section.title === 'placement' ? MapPin : CalendarDays" :size="17" aria-hidden="true" />{{ t(section.title) }}
            </h3>
            <p v-if="section.title === 'placement' && table === 'items'" id="placement-hint" class="m-0 text-sm leading-[1.45] text-muted" :class="invalidField === 'location_id' ? 'text-danger-text' : ''">
              {{ t(invalidField === 'location_id' ? 'placementRequired' : 'placementHint') }}
            </p>
            <div class="grid grid-cols-1 gap-x-4 gap-y-[.85rem] sm:grid-cols-2" :class="section.title === 'datesReminders' ? 'sm:grid-cols-3' : ''">
              <div v-for="key in section.fields" :key="key" class="grid min-w-0 content-start gap-[.4rem]" :class="key === 'name' || textarea.has(key) || section.fields.length === 1 ? 'col-span-full' : ''">
                <div class="flex items-baseline gap-1 text-sm font-semibold">
                  <label :for="`editor-${key}`">{{ t(key) }}</label>
                  <span v-if="required(key)" class="text-accent" aria-hidden="true">*</span>
                </div>
                <template v-if="key === 'name'">
                  <input :id="`editor-${key}`" v-model="form.name" :name="key" class="w-full min-h-11 rounded-lg border border-control-line bg-inset px-[.7rem] py-[.55rem] text-[1.0625rem] font-semibold text-fg transition-colors hover:border-accent/55 focus:border-accent aria-invalid:border-danger-text" required maxlength="500" autocomplete="off"
                    :aria-invalid="invalidField === 'name' || undefined" :aria-describedby="invalidField === 'name' ? 'editor-name-error' : undefined"
                    @input="invalidField === 'name' && (invalidField = undefined)" />
                  <p v-if="invalidField === 'name'" id="editor-name-error" class="m-0 text-sm leading-[1.45] text-danger-text">{{ t('enterName') }}</p>
                </template>
                <div v-else-if="key === 'color'" class="grid grid-cols-[2.75rem_minmax(0,1fr)] gap-2">
                  <input type="color" class="h-11 cursor-pointer rounded-lg border border-control-line bg-inset p-[.2rem]" :value="pickerColor" :aria-label="t('pickColor')" @input="form.color=($event.target as HTMLInputElement).value" />
                  <input :id="`editor-${key}`" v-model="form.color" :name="key" class="w-full min-h-11 rounded-lg border border-control-line bg-inset px-[.7rem] py-[.55rem] text-fg transition-colors hover:border-accent/55 focus:border-accent" :placeholder="t('notSet')" spellcheck="false" autocomplete="off" />
                </div>
                <select v-else-if="options[key]" :id="`editor-${key}`" :name="key" class="w-full min-h-11 rounded-lg border border-control-line bg-inset px-[.7rem] py-[.55rem] text-fg transition-colors hover:border-accent/55 focus:border-accent aria-invalid:border-danger-text" :value="form[key] ?? ''" :required="required(key)"
                  :aria-invalid="invalidField === 'location_id' || undefined" :aria-describedby="table === 'items' ? 'placement-hint' : undefined" @change="select(key,$event)">
                  <option value="">{{ t(required(key) ? 'chooseOption' : 'notSet') }}</option>
                  <option v-for="row in choices(key)" :key="String(row.id)" :value="row.id">{{ display(row) }}</option>
                </select>
                <textarea v-else-if="textarea.has(key)" :id="`editor-${key}`" v-model="form[key]" :name="key" class="w-full min-h-[5.5rem] resize-y rounded-lg border border-control-line bg-inset px-[.7rem] py-[.55rem] text-fg transition-colors hover:border-accent/55 focus:border-accent" rows="2" />
                <input v-else-if="numeric.has(key)" :id="`editor-${key}`" :name="key" class="min-h-11 rounded-lg border border-control-line bg-inset px-[.7rem] py-[.55rem] text-fg transition-colors hover:border-accent/55 focus:border-accent" :class="key === 'sort_order' ? 'w-24' : 'w-full'" type="number" :value="form[key] ?? ''" @input="form[key]=($event.target as HTMLInputElement).value==='' ? (key==='sort_order' ? 0 : null) : ($event.target as HTMLInputElement).valueAsNumber" />
                <input v-else-if="key === 'expiry_date'" :id="`editor-${key}`" :name="key" class="w-full min-h-11 rounded-lg border border-control-line bg-inset px-[.7rem] py-[.55rem] text-fg transition-colors hover:border-accent/55 focus:border-accent" :value="date" type="date" @change="dateChanged" />
                <select v-else-if="key === 'expiry_type'" :id="`editor-${key}`" :name="key" class="w-full min-h-11 rounded-lg border border-control-line bg-inset px-[.7rem] py-[.55rem] text-fg transition-colors hover:border-accent/55 focus:border-accent" :value="form[key] ?? ''" @change="select(key,$event)">
                  <option value="">{{ t('notSet') }}</option><option value="expiration">{{ t('expiration') }}</option><option value="warranty">{{ t('warranty') }}</option>
                </select>
                <input v-else :id="`editor-${key}`" v-model="form[key]" :name="key" class="w-full min-h-11 rounded-lg border border-control-line bg-inset px-[.7rem] py-[.55rem] text-fg transition-colors hover:border-accent/55 focus:border-accent" />
              </div>
            </div>
          </div>
        </form>
        <template v-if="original">
          <div v-if="table==='locations' || table==='zones' || table==='containers'" class="flex flex-wrap items-center gap-[.55rem]">
            <RouterLink v-if="table==='locations'" class="inline-flex cursor-pointer items-center justify-center gap-[.4rem] rounded-lg border border-line bg-paper px-3 py-2 text-fg transition-colors hover:bg-accent-soft" :to="{path:'/inventory/zones/new',query:{location:record}}">+ {{ t('zones') }}</RouterLink>
            <RouterLink v-if="table==='zones' || table==='containers'" class="inline-flex cursor-pointer items-center justify-center gap-[.4rem] rounded-lg border border-line bg-paper px-3 py-2 text-fg transition-colors hover:bg-accent-soft" :to="{path:'/inventory/containers/new',query:{zone:table==='zones'?record:String(original.zone_id),parent:table==='containers'?record:undefined}}">+ {{ t('containers') }}</RouterLink>
            <RouterLink v-if="table==='locations' || table==='containers'" class="inline-flex cursor-pointer items-center justify-center gap-[.4rem] rounded-lg border border-line bg-paper px-3 py-2 text-fg transition-colors hover:bg-accent-soft" :to="{path:'/inventory/items/new',query:{[table==='locations'?'location':'parent']:record}}">+ {{ t('items') }}</RouterLink>
          </div>
          <ItemLinks v-if="table==='items'" :item-id="record" />
          <PhotoPanel v-if="table in kinds" :entity-type="kinds[table as keyof typeof kinds]" :entity-id="record" />
        </template>
        <p v-if="error" class="rounded-lg bg-danger px-[.65rem] py-[.65rem] break-words text-message" role="alert">{{ error }}</p>
      </template>
    </div>
    <footer v-if="original || creating" class="grid gap-3 border-t border-line bg-accent-soft px-[clamp(.8rem,2vw,1.4rem)] py-[.85rem]">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <button type="submit" form="editor-form" class="inline-flex min-w-[8.5rem] cursor-pointer items-center justify-center gap-[.45rem] rounded-lg border border-accent bg-accent px-[.9rem] py-2 font-[650] text-accent-text transition-colors hover:border-accent-strong hover:bg-accent-strong disabled:cursor-not-allowed disabled:opacity-55" :disabled="locked"><Save :size="16" aria-hidden="true" />{{ t('save') }}</button>
        <ConfirmAction v-if="!creating" :label="t('delete')" :message="t('deleteConfirm')" :disabled="locked" destructive @action="commit(true)" />
      </div>
    </footer>
  </section>
  <div class="pointer-events-none fixed inset-x-0 bottom-4 z-50 grid justify-center px-4">
    <Transition name="toast">
      <p v-if="store.notice" class="m-0 flex items-center gap-2 rounded-lg border border-line bg-paper px-[.95rem] py-2 font-[650] text-fg shadow-lg" role="status" aria-live="polite"><CircleCheck :size="18" class="flex-none text-accent" aria-hidden="true" />{{ store.notice }}</p>
    </Transition>
  </div>
</template>
