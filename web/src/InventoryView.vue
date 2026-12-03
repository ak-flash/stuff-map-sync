<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { Folder, Package } from "lucide-vue-next";
import { useRoute } from "vue-router";
import { t } from "./i18n";
import { entryOrder, live, type Entity, inventory, inventoryTree, type Row } from "./inventory";
import { useInventory } from "./store";
import EntityEditor from "./EntityEditor.vue";
import TreeBranch from "./TreeBranch.vue";

const store = useInventory();
const route = useRoute();
const nodes = computed(() => inventoryTree(store.snapshot!.tables));
const table = computed(() => {
  const value = String(route.params.table ?? "");
  return inventory.includes(value as Entity) ? value as Entity : undefined;
});
const record = computed(() => String(route.params.id ?? ""));
const original = computed(() => table.value && record.value ? store.snapshot!.tables[table.value].find(row => row.id === record.value && !row.deleted_at) : undefined);
const defaultContainer = computed(() => table.value === "zones" && original.value ? live(store.snapshot!.tables.containers).find(row => row.zone_id === record.value && row.is_default) : undefined);
const zoneList = computed(() => table.value === "locations" ? live(store.snapshot!.tables.zones).filter(row => row.location_id === record.value).sort(entryOrder) : []);
const relatedItems = computed(() => {
  if (!original.value) return [];
  const items = live(store.snapshot!.tables.items);
  if (table.value === "locations") return items.filter(row => row.location_id === record.value).sort(entryOrder);
  if (table.value === "zones") return items.filter(row => row.location_id === record.value || (defaultContainer.value && row.container_id === defaultContainer.value.id)).sort(entryOrder);
  if (table.value === "containers") return items.filter(row => row.container_id === record.value).sort(entryOrder);
  return [];
});
const showsRelatedItems = computed(() => Boolean(original.value && (table.value === "locations" || table.value === "zones" || table.value === "containers")));
const photos = computed(() => live(store.snapshot!.tables.photos));
const thumbs = ref<Record<string, string>>({});
const loadingThumbs = new Set<string>();
function photoFor(item: Row): Row | undefined {
  return photos.value.filter(photo => photo.entity_type === "item" && photo.entity_id === item.id).sort(entryOrder)[0];
}
function thumbFor(item: Row): string | undefined {
  const blob = photoFor(item)?.blob_id;
  return blob ? thumbs.value[String(blob)] : undefined;
}
async function loadThumb(item: Row) {
  const blob = String(photoFor(item)?.blob_id ?? "");
  if (!blob || thumbs.value[blob] || loadingThumbs.has(blob)) return;
  loadingThumbs.add(blob);
  try { thumbs.value[blob] = URL.createObjectURL(await store.loadPhoto(blob)); }
  catch { /* если файл недоступен, остаётся иконка-заглушка */ }
  finally { loadingThumbs.delete(blob); }
}
watch(relatedItems, items => { for (const item of items) void loadThumb(item); }, { immediate: true });
onBeforeUnmount(() => { for (const url of Object.values(thumbs.value)) URL.revokeObjectURL(url); });
function quantityLabel(value: unknown): string | undefined {
  const quantity = Number(value);
  return Number.isFinite(quantity) && quantity > 0 ? `×${quantity}` : undefined;
}
</script>

<template>
  <div class="grid grid-cols-1 items-start gap-4 md:grid-cols-[minmax(12rem,1fr)_minmax(0,2fr)]">
    <aside class="min-w-0 rounded-[.85rem] border border-line bg-paper px-[clamp(.7rem,1.5vw,1.1rem)] py-4">
      <div class="mb-[.9rem] flex flex-wrap items-center justify-between gap-[.65rem]"><h1 class="m-0 text-[1.35rem] font-bold">{{ t('inventory') }}</h1><RouterLink class="inline-flex cursor-pointer items-center justify-center gap-[.4rem] rounded-lg border border-line bg-paper px-3 py-2 text-fg transition-colors hover:bg-accent-soft" to="/inventory/locations/new">+ {{ t('newLocation') }}</RouterLink></div>
      <TreeBranch v-if="nodes.length" :nodes="nodes" /><p v-else class="text-muted">{{ t('empty') }}</p>
    </aside>
    <div v-if="table && record" class="grid min-w-0 gap-4">
      <EntityEditor :key="`${table}/${record}/${route.query.zone}/${route.query.location}/${route.query.parent}`" :table="table" :record="record" />
      <section v-if="table === 'locations' && original" class="min-w-0 rounded-[.85rem] border border-line bg-paper p-[clamp(.8rem,2vw,1.4rem)]" aria-labelledby="location-zones-title">
        <header class="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-[.9rem]">
          <h2 id="location-zones-title" class="m-0 flex items-center gap-[.55rem] text-[1.15rem] font-[650]">
            {{ t('zones') }}
            <span class="grid min-h-[2.35rem] min-w-[2.35rem] flex-none place-items-center rounded-full bg-accent-soft px-2 font-[750] text-accent">{{ zoneList.length }}</span>
          </h2>
          <RouterLink class="inline-flex cursor-pointer items-center justify-center gap-[.4rem] rounded-lg border border-line bg-paper px-3 py-2 text-fg transition-colors hover:bg-accent-soft" :to="{path:'/inventory/zones/new',query:{location:record}}">+ {{ t('addZone') }}</RouterLink>
        </header>
        <div v-if="zoneList.length" class="grid gap-[.35rem] py-3">
          <RouterLink v-for="zone in zoneList" :key="String(zone.id)" class="group flex min-h-[3.1rem] items-center gap-[.65rem] rounded-[.6rem] border border-transparent px-[.65rem] py-[.55rem] text-fg no-underline transition-[background-color,border-color,transform] hover:-translate-y-px hover:border-line hover:bg-bg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent active:translate-y-0 active:bg-accent-soft" :aria-label="`${t('openZone')}: ${zone.name}`" :title="t('openZone')" :to="`/inventory/zones/${encodeURIComponent(String(zone.id))}`">
            <span class="flex min-w-0 flex-1 items-center gap-[.65rem]">
              <span class="grid size-8 flex-none place-items-center rounded-lg bg-accent-soft text-accent" aria-hidden="true"><Folder :size="17" /></span>
              <span class="min-w-0 break-words font-[650]">{{ zone.name }}</span>
            </span>
            <span v-if="zone.is_favorite" class="flex-none text-sm text-muted" :aria-label="t('is_favorite')">★</span>
            <span class="flex-none text-[1.1rem] text-muted" aria-hidden="true">→</span>
          </RouterLink>
        </div>
        <p v-else class="m-0 py-4 text-muted">{{ t('zonesEmpty') }}</p>
      </section>
      <section v-if="showsRelatedItems" class="min-w-0 rounded-[.85rem] border border-line bg-paper p-[clamp(.8rem,2vw,1.4rem)]" aria-labelledby="related-items-title">
        <header class="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-[.9rem]">
          <h2 id="related-items-title" class="m-0 flex items-center gap-[.55rem] text-[1.15rem] font-[650]">
            {{ t('relatedItems') }}
            <span class="grid min-h-[2.35rem] min-w-[2.35rem] flex-none place-items-center rounded-full bg-accent-soft px-2 font-[750] text-accent">{{ relatedItems.length }}</span>
          </h2>
          <RouterLink class="inline-flex cursor-pointer items-center justify-center gap-[.4rem] rounded-lg border border-line bg-paper px-3 py-2 text-fg transition-colors hover:bg-accent-soft" :to="{path:'/inventory/items/new',query: table === 'locations' ? {location: record} : table === 'zones' && defaultContainer ? {parent: defaultContainer.id} : {parent: record}}">
            + {{ t('addItem') }}
          </RouterLink>
        </header>
        <div v-if="relatedItems.length" class="grid gap-[.35rem] py-3">
          <RouterLink v-for="item in relatedItems" :key="String(item.id)" class="flex min-h-[3.1rem] items-center gap-[.65rem] rounded-[.6rem] border border-transparent px-[.65rem] py-[.55rem] text-fg no-underline transition-colors hover:border-line hover:bg-bg active:bg-accent-soft" :to="`/inventory/items/${encodeURIComponent(String(item.id))}`">
            <span class="flex min-w-0 flex-1 items-center gap-[.65rem]">
              <span class="grid size-8 flex-none place-items-center overflow-hidden rounded-lg bg-accent-soft text-accent" aria-hidden="true">
                <img v-if="thumbFor(item)" :src="thumbFor(item)" alt="" loading="lazy" class="size-full object-cover" />
                <Package v-else :size="17" />
              </span>
              <span class="min-w-0 break-words font-[650]">{{ item.name }}</span>
            </span>
            <span v-if="quantityLabel(item.quantity)" class="flex-none text-sm text-muted">{{ quantityLabel(item.quantity) }}</span>
            <span class="flex-none text-[1.1rem] text-muted" aria-hidden="true">→</span>
          </RouterLink>
        </div>
        <p v-else class="m-0 py-4 text-muted">{{ t('relatedItemsEmpty') }}</p>
      </section>
    </div>
    <section v-else class="rounded-[.85rem] border border-line bg-paper p-[clamp(.8rem,2vw,1.4rem)]"><p class="text-muted">{{ t('createHint') }}</p></section>
  </div>
</template>
