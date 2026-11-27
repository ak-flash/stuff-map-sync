<script setup lang="ts">
import { Box, Folder, MapPin, Package } from "lucide-vue-next";
import { t } from "./i18n";
import type { Node } from "./inventory";

defineProps<{ nodes: Node[] }>();
const icons = { locations:MapPin, zones:Folder, containers:Box, items:Package };
</script>

<template>
  <ul class="tree">
    <li v-for="node in nodes" :key="`${node.table}/${node.row.id}`">
      <RouterLink :to="`/inventory/${node.table}/${encodeURIComponent(String(node.row.id))}`">
        <component :is="icons[node.table]" :size="16" />
        {{ node.row.is_default ? t('defaultContainer') : node.row.name }} <span v-if="node.row.is_favorite" aria-hidden="true">★</span>
      </RouterLink>
      <TreeBranch v-if="node.children.length" :nodes="node.children" />
    </li>
  </ul>
</template>
