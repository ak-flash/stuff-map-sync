<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { api, type ArchiveResult } from "./api";
import { t } from "./i18n";
import { useInventory } from "./store";
import ConfirmAction from "./ConfirmAction.vue";

const route=useRoute(); const store=useInventory();
const section=computed(()=>route.params.section as "backups"|"conflicts");
const archives=ref<string[]>([]); const upload=ref<File>(); const busy=ref(false); const error=ref(""); const status=ref("");
async function list() { archives.value=(await (await api("/admin/backups",store.token)).json()).archives; }
async function run(action:()=>Promise<unknown>) { busy.value=true; error.value=""; status.value=""; try {await action();} catch(e) {error.value=(e as Error).message;} finally {busy.value=false;} }
watch(section,s=>{if(s==="backups") void run(list);},{immediate:true});
async function exportZip() {
  const response=await api("/admin/export",store.token,{});
  const link=document.createElement("a"); const url=URL.createObjectURL(await response.blob());
  link.href=url; link.download=response.headers.get("content-disposition")?.match(/filename="([^"]+)"/)?.[1] ?? "stuffmap.zip";
  document.body.append(link); link.click(); link.remove(); setTimeout(()=>URL.revokeObjectURL(url),30000);
  await list();
}
async function restore(name?:string) {
  let response:Response;
  if(name) response=await api(`/admin/restore-archive/${encodeURIComponent(name)}`,store.token,{});
  else {
    if(!upload.value) return;
    const data=new FormData(); data.append("file",upload.value);
    response=await api("/admin/import",store.token,data); upload.value=undefined;
  }
  const result=await response.json() as ArchiveResult;
  status.value=`${t('serverRestored')} ${t('rollback')}: ${result.rollback}`;
  await store.refresh(); await list();
}
</script>

<template>
  <section class="min-w-0 rounded-[.85rem] border border-line bg-paper p-[clamp(.8rem,2vw,1.4rem)]">
    <div class="mb-[.9rem] flex flex-wrap items-center justify-between gap-[.65rem]"><h1 class="m-0 text-[1.35rem] font-bold">{{t(section)}}</h1></div>
    <template v-if="section==='conflicts'">
      <p v-if="!store.conflicts.length" class="m-0 text-muted">{{t('empty')}}</p>
      <p v-else class="m-0 text-muted">{{t('conflictHint')}}</p>
      <article v-for="blocked in store.conflicts" :key="blocked.key" class="mt-4 border-t border-line pt-4 first:mt-0 first:border-t-0 first:pt-0">
        <div v-for="conflict in blocked.conflicts" :key="conflict.operation_id" class="grid grid-cols-1 items-start gap-[.8rem] max-[475px]:grid-cols-1 sm:grid-cols-2">
          <div class="min-w-0">
            <h2 class="m-0 mb-1 text-[1.05rem] font-semibold">{{t('mine')}} · {{t(conflict.table)}}</h2>
            <pre class="m-0 whitespace-pre-wrap break-words rounded-md bg-bg p-[.65rem]">{{JSON.stringify(blocked.changes.find(c=>c.operation_id===conflict.operation_id),null,2)}}</pre>
          </div>
          <div class="min-w-0">
            <h2 class="m-0 mb-1 text-[1.05rem] font-semibold">{{t('server')}} · {{t('rev')}} {{ conflict.actual_revision }}</h2>
            <pre class="m-0 whitespace-pre-wrap break-words rounded-md bg-bg p-[.65rem]">{{JSON.stringify({deleted:conflict.deleted,...conflict.data},null,2)}}</pre>
          </div>
        </div>
        <div class="mt-2 flex flex-wrap items-center gap-[.55rem]"><ConfirmAction :label="t('useMine')" :message="t('useMine')+'?'" :disabled="busy || blocked.database.generation!==store.snapshot?.generation" @action="run(()=>store.resolve(blocked,true))" />
        <button :disabled="busy" class="inline-flex min-h-[2.35rem] cursor-pointer items-center justify-center gap-[.4rem] rounded-lg border border-line bg-paper px-[.65rem] py-[.44rem] text-fg transition-colors hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-55" @click="run(()=>store.resolve(blocked,false))">{{t('useServer')}}</button></div>
      </article>
    </template>
    <template v-else>
      <div class="flex flex-wrap items-center gap-[.55rem]"><button type="button" class="inline-flex min-h-[2.35rem] cursor-pointer items-center justify-center gap-[.4rem] rounded-lg border border-accent bg-accent px-[.65rem] py-[.44rem] font-semibold text-accent-text transition-colors hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-55" :disabled="busy" @click="run(exportZip)">{{t('exportZip')}}</button>
      <label class="grid gap-[.25rem] text-[.9rem]">{{t('file')}} <input type="file" accept=".zip,application/zip" :disabled="busy" class="max-w-full text-[.9rem]" @change="upload=($event.target as HTMLInputElement).files?.[0]" /></label>
      <ConfirmAction :label="t('importZip')" :message="t('importConfirm')" :disabled="busy || !upload" @action="run(()=>restore())" /></div>
      <ul class="mt-4 grid list-none p-0"><li v-for="name in archives" :key="name" class="flex flex-wrap items-center justify-between gap-[.45rem] border-b border-line py-[.45rem]"><span class="min-w-0 break-words">{{name}}</span>
        <ConfirmAction :label="t('restore')" :message="t('importConfirm')" :disabled="busy" @action="run(()=>restore(name))" />
      </li></ul>
      <p v-if="!archives.length" class="m-0 text-muted">{{t('noBackup')}}</p>
    </template>
    <p v-if="status" class="mt-3 rounded-lg bg-notice p-[.65rem] break-words text-message" role="status">{{status}}</p>
    <p v-if="error" class="mt-3 rounded-lg bg-danger p-[.65rem] break-words text-danger-text" role="alert">{{error}}</p>
  </section>
</template>
