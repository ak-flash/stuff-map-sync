<script setup lang="ts">
import { computed, onUnmounted, ref, watchEffect } from "vue";
import { Archive, Box, Heart, Search, Trash2, Tags, SlidersHorizontal, CircleAlert, RefreshCw, Sun, Moon, LogOut } from "lucide-vue-next";
import { language, t, type Label } from "./i18n";
import { useInventory } from "./store";

const store = useInventory();
const tokenValue = ref(store.token);
const busy = ref(false);
const error = ref("");
const theme = ref(localStorage.getItem("stuffmap-lan:theme") ?? "system");
const systemTheme = window.matchMedia("(prefers-color-scheme: dark)");
const systemDark = ref(systemTheme.matches);
const isDark = computed(() => theme.value === "dark" || (theme.value !== "light" && systemDark.value));
const themeLabel = computed(() => t(isDark.value ? "switchToLightTheme" : "switchToDarkTheme"));

function updateSystemTheme(event: MediaQueryListEvent) {
  systemDark.value = event.matches;
}
systemTheme.addEventListener("change", updateSystemTheme);
onUnmounted(() => systemTheme.removeEventListener("change", updateSystemTheme));

function toggleTheme() {
  theme.value = isDark.value ? "light" : "dark";
}
watchEffect(() => {
  document.documentElement.lang = language.value;
  document.documentElement.dataset.theme = theme.value;
  localStorage.setItem("stuffmap-lan:language",language.value);
  localStorage.setItem("stuffmap-lan:theme",theme.value);
});
const nav = [
  ["inventory","/inventory",Box],["search","/records/search",Search],["favorites","/records/favorites",Heart],
  ["tags","/records/tags",Tags],["custom_fields","/records/custom_fields",SlidersHorizontal],["trash","/records/trash",Trash2],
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
  <header class="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-paper px-[clamp(.8rem,3vw,2.5rem)] py-[.9rem]">
    <div class="flex min-w-0 items-center gap-2">
      <RouterLink to="/inventory" class="flex items-center gap-2 text-[1.3rem] font-[750]"> <Box :size="23" /> StuffMap <small class="rounded-full bg-accent-soft px-2 py-[.15rem] text-[.78rem] text-accent">LAN</small></RouterLink>
      <span v-if="store.snapshot" class="rounded-full border border-line px-2 py-[.15rem] text-[.78rem] text-muted">{{ t('serviceVersion') }} {{ store.snapshot.service_version }}</span>
    </div>
    <div class="flex min-w-0 flex-wrap items-center justify-end gap-3">
      <span v-if="store.snapshot" class="rounded-full bg-accent-soft px-2 py-[.15rem] text-[.78rem] text-accent" role="status">{{ t('dataVersion') }} {{ store.snapshot.rev }}</span>
      <div class="flex flex-wrap items-center gap-[.55rem]">
        <label class="sr-only" for="language">{{ t('language') }}</label><select id="language" v-model="language" class="rounded-lg border border-line bg-paper px-[.7rem] py-[.55rem] text-fg"><option value="ru">RU</option><option value="en">EN</option></select>
        <button class="grid size-11 cursor-pointer place-items-center rounded-lg border border-line bg-paper p-0 text-fg transition-colors hover:bg-accent-soft" type="button" :aria-label="themeLabel" :title="themeLabel" @click="toggleTheme">
          <component :is="isDark ? Sun : Moon" :size="20" aria-hidden="true" />
        </button>
        <button v-if="store.token" class="grid size-11 cursor-pointer place-items-center rounded-lg border border-line bg-paper p-0 text-fg transition-colors hover:bg-accent-soft" type="button" :aria-label="t('disconnect')" :title="t('disconnect')" @click="store.disconnect()">
          <LogOut :size="20" aria-hidden="true" />
        </button>
      </div>
    </div>
  </header>
  <main class="mx-auto max-w-7xl p-4 sm:p-6">
    <form v-if="!store.token || (!store.snapshot && store.error)" class="mx-auto mt-12 grid max-w-md gap-4 rounded-xl border border-line bg-paper p-[clamp(.8rem,2vw,1.4rem)]" @submit.prevent="connect">
      <h1 class="text-2xl font-semibold">{{ t('connect') }}</h1><p>{{ t('disconnected') }}</p>
      <label class="grid gap-[.22rem]">{{ t('token') }} <input v-model="tokenValue" type="password" autocomplete="off" required class="w-full min-h-11 rounded-lg border border-line bg-paper px-[.7rem] py-[.55rem] text-fg" /></label>
      <button class="inline-flex cursor-pointer items-center justify-center gap-2 rounded-lg border border-accent bg-accent px-3 py-2 font-semibold text-accent-text transition-colors hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-55" :disabled="busy">{{ t('connect') }}</button>
      <p v-if="error || store.error" role="alert" class="rounded-lg bg-danger px-[.65rem] py-[.65rem] break-words text-message">{{ error || store.error?.message }}</p>
    </form>
    <p v-else-if="!store.snapshot" role="status">{{ t('loading') }}</p>
    <template v-else>
      <div v-if="store.error" role="alert" class="mb-4 rounded-lg bg-danger px-[.65rem] py-[.65rem] break-words text-message">{{ t('offline') }} {{ store.error.message }}</div>
      <div class="mb-4 flex flex-wrap items-center justify-between gap-3 max-[560px]:items-start">
        <nav class="flex min-w-0 flex-wrap items-center gap-[.55rem]" :aria-label="t('inventory')">
          <RouterLink v-for="[label, path, Icon] in nav" :key="label" :to="path" class="inline-flex items-center gap-[.4rem] rounded-[.4rem] p-[.45rem] transition-colors hover:bg-accent-soft [&.router-link-active]:bg-accent-soft"><component :is="Icon" :size="17" />{{ t(label as Label) }}<span v-if="label==='conflicts' && store.conflicts.length" class="rounded-full bg-accent-soft px-[.45rem] py-[.1rem] text-[.78rem] text-accent">{{ store.conflicts.length }}</span></RouterLink>
        </nav>
        <button class="inline-flex flex-none cursor-pointer items-center gap-[.4rem] whitespace-nowrap rounded-lg border border-line bg-paper px-3 py-2 text-fg transition-colors hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-55" :aria-label="t('refresh')" :title="t('refresh')" type="button" @click="store.refresh()"><RefreshCw :size="15" :class="{ 'animate-spin': store.loading }" /><span class="hidden min-[561px]:inline">{{ t('refresh') }}</span></button>
      </div>
      <RouterView />
    </template>
  </main>
</template>
