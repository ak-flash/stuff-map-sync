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
  <section class="panel">
    <div class="section-title"><h1>{{t(section)}}</h1></div>
    <template v-if="section==='conflicts'">
      <p v-if="!store.conflicts.length" class="muted">{{t('empty')}}</p>
      <p v-else>{{t('conflictHint')}}</p>
      <article v-for="blocked in store.conflicts" :key="blocked.key" class="subsection">
        <div v-for="conflict in blocked.conflicts" :key="conflict.operation_id" class="versions">
          <div><h2>{{t('mine')}} · {{t(conflict.table)}}</h2><pre>{{JSON.stringify(blocked.changes.find(c=>c.operation_id===conflict.operation_id),null,2)}}</pre></div>
          <div><h2>{{t('server')}} · {{t('rev')}} {{ conflict.actual_revision }}</h2><pre>{{JSON.stringify({deleted:conflict.deleted,...conflict.data},null,2)}}</pre></div>
        </div>
        <div class="actions mt-2"><ConfirmAction :label="t('useMine')" :message="t('useMine')+'?'" :disabled="busy || blocked.database.generation!==store.snapshot?.generation" @action="run(()=>store.resolve(blocked,true))" />
        <button :disabled="busy" @click="run(()=>store.resolve(blocked,false))">{{t('useServer')}}</button></div>
      </article>
    </template>
    <template v-else>
      <div class="actions"><button type="button" class="primary" :disabled="busy" @click="run(exportZip)">{{t('exportZip')}}</button>
      <label class="file-label">{{t('file')}} <input type="file" accept=".zip,application/zip" :disabled="busy" @change="upload=($event.target as HTMLInputElement).files?.[0]" /></label>
      <ConfirmAction :label="t('importZip')" :message="t('importConfirm')" :disabled="busy || !upload" @action="run(()=>restore())" /></div>
      <ul class="record-list mt-4"><li v-for="name in archives" :key="name"><span>{{name}}</span>
        <ConfirmAction :label="t('restore')" :message="t('importConfirm')" :disabled="busy" @action="run(()=>restore(name))" />
      </li></ul>
      <p v-if="!archives.length" class="muted">{{t('noBackup')}}</p>
    </template>
    <p v-if="status" class="notice" role="status">{{status}}</p>
    <p v-if="error" class="error" role="alert">{{error}}</p>
  </section>
</template>
