<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import { t } from "./i18n";
import { type Entity, inventory, inventoryTree } from "./inventory";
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
</script>

<template>
  <div class="inventory-grid">
    <aside class="panel min-w-0">
      <div class="section-title"><h1>{{ t('inventory') }}</h1><RouterLink class="button" to="/inventory/locations/new">+ {{ t('newLocation') }}</RouterLink></div>
      <TreeBranch v-if="nodes.length" :nodes="nodes" /><p v-else class="muted">{{ t('empty') }}</p>
    </aside>
    <EntityEditor v-if="table && record" :key="`${table}/${record}/${route.query.zone}/${route.query.location}/${route.query.parent}`" :table="table" :record="record" />
    <section v-else class="panel"><p class="muted">{{ t('createHint') }}</p></section>
  </div>
</template>
