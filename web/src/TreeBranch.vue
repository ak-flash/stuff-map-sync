<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { Archive, Box, ChevronDown, ChevronRight, Grid2X2 } from "lucide-vue-next";
import { useRoute } from "vue-router";
import type { Node } from "./inventory";

const props = withDefaults(defineProps<{ nodes: Node[]; depth?: number; mode?: "locations" | "containers" }>(), { mode: "locations" });
const route = useRoute();
const expanded = ref<Set<string>>(new Set());
const key = (node: Node) => `${node.table}/${node.row.id}`;
const active = (node: Node) => route.params.table === node.table && String(route.params.id) === String(node.row.id);
const visible = computed(() => props.nodes.filter(node => node.table !== "items" && !node.row.is_default));
const containers = (node: Node) => node.children.filter(child => child.table === "containers" && !child.row.is_default);
const zones = (node: Node) => node.children.filter(child => child.table === "zones");
const quantity = (value: unknown): number => {
  const parsed = Number(value ?? 1);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
};
const itemCount = (node: Node): number => node.children.reduce((count, child) => count + (child.table === "items" ? quantity(child.row.quantity) : itemCount(child)), 0);
const containerCount = (node: Node): number => containers(node).reduce((count, child) => count + 1 + containerCount(child), 0);
const isExpanded = (node: Node) => expanded.value.has(key(node));
onMounted(() => {
  for (const node of props.nodes.filter(node => node.table === "locations" || (node.table === "zones" && node.children.some(child => child.table === "containers")))) expanded.value.add(key(node));
});
function toggle(node: Node) {
  const next = new Set(expanded.value);
  const nodeKey = key(node);
  next.has(nodeKey) ? next.delete(nodeKey) : next.add(nodeKey);
  expanded.value = next;
}
</script>

<template>
  <div v-if="mode === 'locations'" class="mt-[.4rem] grid gap-4">
    <section v-for="location in visible" :key="key(location)" class="overflow-hidden rounded-[1.35rem] border-2 border-line bg-paper shadow-[0_2px_8px_color-mix(in_srgb,var(--fg)_8%,transparent)]">
      <header class="flex min-h-[3.6rem] flex-wrap items-center gap-3 px-[1.1rem] py-[.6rem] max-[760px]:items-start" :class="active(location) ? 'bg-accent-soft' : ''">
        <RouterLink class="flex min-w-0 flex-1 items-center gap-3 text-fg no-underline" :to="`/inventory/locations/${location.row.id}`">
          <span class="truncate text-[1.2rem] font-bold tracking-[-.01em] max-[475px]:text-[1.1rem]">{{ location.row.name }}</span>
        </RouterLink>
        <div class="flex flex-none items-center gap-[.4rem] max-[760px]:w-full max-[760px]:justify-end">
          <span v-if="zones(location).length" class="inline-flex min-h-7 items-center gap-1 whitespace-nowrap rounded-[.55rem] bg-[var(--zone-badge-bg)] px-[.45rem] py-[.24rem] text-[.82rem] font-[650] text-[var(--zone-badge-fg)] max-[475px]:text-[.78rem]"><Grid2X2 :size="16" />{{ zones(location).length }}</span>
          <span v-if="containerCount(location)" class="inline-flex min-h-7 items-center gap-1 whitespace-nowrap rounded-[.55rem] bg-bg px-[.45rem] py-[.24rem] text-[.82rem] font-[650] text-muted max-[475px]:text-[.78rem] [&_svg]:flex-none"><Archive :size="16" />{{ containerCount(location) }}</span>
          <span v-if="itemCount(location)" class="inline-flex min-h-7 items-center gap-1 whitespace-nowrap rounded-[.55rem] bg-bg px-[.45rem] py-[.24rem] text-[.82rem] font-[650] text-muted max-[475px]:text-[.78rem] [&_svg]:flex-none"><Box :size="16" />{{ itemCount(location) }}</span>
          <button v-if="zones(location).length" class="grid size-[2.3rem] flex-none cursor-pointer place-items-center rounded-lg border-0 bg-transparent p-0 text-muted transition-colors hover:bg-bg hover:text-fg" type="button" :aria-expanded="isExpanded(location)" aria-label="Развернуть или свернуть место" @click="toggle(location)">
            <ChevronDown v-if="isExpanded(location)" :size="24" />
            <ChevronRight v-else :size="24" />
          </button>
        </div>
      </header>
      <div v-if="isExpanded(location)" class="border-t-2 border-line px-[1.1rem] pt-[.45rem] pb-[.6rem]">
        <template v-for="zone in zones(location)" :key="key(zone)">
          <article class="relative grid min-h-[2.7rem] grid-cols-[2rem_minmax(0,1fr)_auto] items-center gap-x-2 max-[760px]:grid-cols-[2rem_minmax(0,1fr)]" :class="active(zone) ? '-mx-2 rounded-[.55rem] bg-accent-soft px-2' : ''">
            <button v-if="containers(zone).length" class="grid size-[2.3rem] cursor-pointer place-items-center justify-self-center rounded-lg border-0 bg-transparent p-0 text-muted transition-colors hover:bg-bg hover:text-fg" type="button" :aria-expanded="isExpanded(zone)" aria-label="Развернуть или свернуть зону" @click="toggle(zone)">
              <ChevronDown v-if="isExpanded(zone)" :size="23" />
              <ChevronRight v-else :size="23" />
            </button>
            <span v-else class="w-[2.3rem]" />
            <div class="col-start-2 flex min-w-0 items-center gap-2">
              <span class="size-4 rounded-full shadow-[0_0_0_1px_color-mix(in_srgb,var(--fg)_8%,transparent)]" :style="{ backgroundColor: String(zone.row.color || '#2196f3') }" />
              <RouterLink class="flex min-w-0 items-center gap-[.6rem] text-fg no-underline [&_svg]:flex-none [&_svg]:text-muted" :to="`/inventory/zones/${zone.row.id}`"><span class="truncate text-base font-semibold tracking-normal max-[475px]:text-[.95rem]">{{ zone.row.name }}</span></RouterLink>
            </div>
            <div class="col-start-3 flex min-w-0 flex-none items-center gap-[.4rem] max-[760px]:col-start-2 max-[760px]:w-full max-[760px]:justify-start max-[760px]:pb-[.35rem]">
              <span v-if="containers(zone).length" class="inline-flex min-h-7 items-center gap-1 whitespace-nowrap rounded-[.55rem] bg-bg px-[.45rem] py-[.24rem] text-[.82rem] font-[650] text-muted max-[475px]:text-[.78rem] [&_svg]:flex-none"><Archive :size="16" />{{ containers(zone).length }}</span>
              <span v-if="itemCount(zone)" class="inline-flex min-h-7 items-center gap-1 whitespace-nowrap rounded-[.55rem] bg-bg px-[.45rem] py-[.24rem] text-[.82rem] font-[650] text-muted max-[475px]:text-[.78rem] [&_svg]:flex-none"><Box :size="16" />{{ itemCount(zone) }}</span>
            </div>
          </article>
          <div v-if="isExpanded(zone)" class="my-[.15rem] mb-[.35rem] border-l-[3px] border-accent pl-[.55rem]"><TreeBranch :nodes="zone.children" mode="containers" /></div>
        </template>
      </div>
    </section>
  </div>

  <div v-else class="grid gap-[.35rem]">
    <template v-for="container in visible" :key="key(container)">
      <article class="grid min-h-[2.5rem] grid-cols-[2.3rem_minmax(0,1fr)_auto] items-center gap-[.4rem]" :class="active(container) ? '-mx-2 rounded-[.55rem] bg-accent-soft px-2' : ''">
        <button v-if="container.children.length" class="grid size-[2.3rem] cursor-pointer place-items-center rounded-lg border-0 bg-transparent p-0 text-muted transition-colors hover:bg-bg hover:text-fg" type="button" :aria-expanded="isExpanded(container)" aria-label="Развернуть или свернуть контейнер" @click="toggle(container)">
          <ChevronDown v-if="isExpanded(container)" :size="21" />
          <ChevronRight v-else :size="21" />
        </button>
        <span v-else class="w-[2.3rem]" />
        <RouterLink class="flex min-w-0 items-center gap-[.6rem] text-fg no-underline [&_svg]:flex-none [&_svg]:text-muted" :to="`/inventory/containers/${container.row.id}`"><Archive :size="22" /><span class="truncate text-[.95rem] font-medium max-[475px]:text-[.95rem]">{{ container.row.name }}</span></RouterLink>
        <span v-if="itemCount(container)" class="inline-flex min-h-7 items-center gap-1 whitespace-nowrap rounded-[.55rem] bg-bg px-[.45rem] py-[.24rem] text-[.82rem] font-[650] text-muted max-[475px]:text-[.78rem]"><Box :size="16" />{{ itemCount(container) }}</span>
      </article>
      <div v-if="isExpanded(container)" class="ml-[1.8rem] border-l-[3px] border-accent pl-4"><TreeBranch :nodes="container.children" mode="containers" /></div>
    </template>
  </div>
</template>
