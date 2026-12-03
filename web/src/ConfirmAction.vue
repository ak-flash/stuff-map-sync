<script setup lang="ts">
import { Dialog, DialogPanel, DialogTitle } from "@headlessui/vue";
import { Trash2 } from "lucide-vue-next";
import { t } from "./i18n";

defineProps<{ label:string; message:string; disabled?:boolean; destructive?:boolean }>();
const emit = defineEmits<{ action:[] }>();
import { ref } from "vue";
const open = ref(false);
</script>

<template>
  <button type="button" class="inline-flex cursor-pointer items-center justify-center gap-[.4rem] rounded-lg border px-3 py-2 transition-colors disabled:cursor-not-allowed disabled:opacity-55" :class="destructive ? 'border-transparent bg-transparent text-danger-text hover:bg-danger-text/10' : 'border-line bg-paper text-fg hover:bg-accent-soft'" :disabled="disabled" @click="open=true"><Trash2 v-if="destructive" :size="16" aria-hidden="true" />{{ label }}</button>
  <Dialog :open="open" class="fixed inset-0 z-50 grid place-items-center p-4" @close="open=false">
    <div class="absolute inset-0 bg-black/60" aria-hidden="true" />
    <DialogPanel class="relative max-w-md rounded-xl border border-line bg-paper p-[clamp(.8rem,2vw,1.4rem)]">
      <DialogTitle class="text-lg font-semibold">{{ message }}</DialogTitle>
      <div class="mt-4 flex flex-wrap items-center gap-2"><button type="button" class="inline-flex cursor-pointer items-center justify-center gap-[.4rem] rounded-lg border border-line bg-paper px-3 py-2 text-fg transition-colors hover:bg-accent-soft" @click="open=false">{{ t('cancel') }}</button>
      <button type="button" class="inline-flex cursor-pointer items-center justify-center gap-[.4rem] rounded-lg border px-3 py-2 font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-55" :class="destructive ? 'border-[#ad2432] bg-[#ad2432] text-white hover:bg-[#931e29]' : 'border-accent bg-accent text-accent-text hover:bg-accent/90'" @click="open=false; emit('action')">{{ label }}</button></div>
    </DialogPanel>
  </Dialog>
</template>
