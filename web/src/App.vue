<script setup lang="ts">
import { ref, watchEffect } from "vue";
import { Archive, Box, Heart, Search, Trash2, Tags, CircleAlert, RefreshCw } from "lucide-vue-next";
import { language, t, type Label } from "./i18n";
import { useInventory } from "./store";

const store = useInventory();
const tokenValue = ref(store.token);
const busy = ref(false);
const error = ref("");
const theme = ref(localStorage.getItem("stuffmap-lan:theme") ?? "system");
watchEffect(() => {
  document.documentElement.lang = language.value;
  document.documentElement.dataset.theme = theme.value;
  localStorage.setItem("stuffmap-lan:language",language.value);
  localStorage.setItem("stuffmap-lan:theme",theme.value);
});
const nav = [
  ["inventory","/inventory",Box],["search","/records/search",Search],["favorites","/records/favorites",Heart],
  ["tags","/records/tags",Tags],["custom_fields","/records/custom_fields",Tags],["trash","/records/trash",Trash2],
  ["conflicts","/admin/conflicts",CircleAlert],["backups","/admin/backups",Archive],
] as const;
async function connect() {
  busy.value=true; error.value="";
  try { await store.connect(tokenValue.value); tokenValue.value=""; }
  catch (e) { error.value=(e as Error).message; }
  finally { busy.value=false; }
}
</script>

<template>
  <header class="topbar"><RouterLink to="/inventory" class="brand"><Box :size="23" /> StuffMap <small>LAN</small></RouterLink>
    <div class="actions">
      <label class="sr-only" for="language">{{ t('language') }}</label><select id="language" v-model="language"><option value="ru">RU</option><option value="en">EN</option></select>
      <label class="sr-only" for="theme">{{ t('theme') }}</label><select id="theme" v-model="theme"><option value="system">{{ t('system') }}</option><option value="light">{{ t('light') }}</option><option value="dark">{{ t('dark') }}</option></select>
      <button v-if="store.token" type="button" @click="store.disconnect()">{{ t('disconnect') }}</button>
    </div>
  </header>
  <main class="mx-auto max-w-7xl p-4 sm:p-6">
    <form v-if="!store.token || (!store.snapshot && store.error)" class="panel mx-auto mt-12 grid max-w-md gap-4" @submit.prevent="connect">
      <h1 class="text-2xl font-semibold">{{ t('connect') }}</h1><p>{{ t('disconnected') }}</p>
      <label>{{ t('token') }} <input v-model="tokenValue" type="password" autocomplete="off" required /></label>
      <button class="primary" :disabled="busy">{{ t('connect') }}</button>
      <p v-if="error || store.error" role="alert" class="error">{{ error || store.error?.message }}</p>
    </form>
    <p v-else-if="!store.snapshot" role="status">{{ t('loading') }}</p>
    <template v-else>
      <nav class="nav mb-4" :aria-label="t('inventory')">
        <RouterLink v-for="[label, path, Icon] in nav" :key="label" :to="path"><component :is="Icon" :size="17" />{{ t(label as Label) }}<span v-if="label==='conflicts' && store.conflicts.length" class="badge">{{ store.conflicts.length }}</span></RouterLink>
      </nav>
      <div v-if="store.error" role="alert" class="error mb-4">{{ t('offline') }} {{ store.error.message }}</div>
      <div class="actions mb-4 muted" role="status"><span>{{ t('rev') }} {{ store.snapshot.rev }}</span><button :aria-label="t('refresh')" :title="t('refresh')" type="button" @click="store.refresh()"><RefreshCw :size="15" :class="{ 'animate-spin': store.loading }" /></button></div>
      <RouterView />
    </template>
  </main>
</template>
