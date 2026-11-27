<script setup lang="ts">
import { Dialog, DialogPanel, DialogTitle } from "@headlessui/vue";
import { t } from "./i18n";

defineProps<{ label:string; message:string; disabled?:boolean }>();
const emit = defineEmits<{ action:[] }>();
import { ref } from "vue";
const open = ref(false);
</script>

<template>
  <button type="button" :disabled="disabled" @click="open=true">{{ label }}</button>
  <Dialog :open="open" class="fixed inset-0 z-50 grid place-items-center p-4" @close="open=false">
    <div class="absolute inset-0 bg-black/60" aria-hidden="true" />
    <DialogPanel class="panel relative max-w-md">
      <DialogTitle class="text-lg font-semibold">{{ message }}</DialogTitle>
      <div class="actions mt-4"><button type="button" @click="open=false">{{ t('cancel') }}</button>
      <button type="button" class="primary" @click="open=false; emit('action')">{{ label }}</button></div>
    </DialogPanel>
  </Dialog>
</template>
