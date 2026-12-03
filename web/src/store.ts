import { useMutation, useQuery, useQueryClient } from "@tanstack/vue-query";
import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { api, postChanges, readSnapshot } from "./api";
import { id, type Snapshot, type Conflict, type Mutation } from "./inventory";

type Blocked = { key: string; database: Pick<Snapshot, "database_id" | "generation">; changes: Mutation[]; conflicts: Conflict[]; atomic: boolean };
const BLOCKED = "stuffmap-lan:conflicts:v1";

function storedConflicts(): Blocked[] {
  try { return JSON.parse(localStorage.getItem(BLOCKED) ?? "[]"); }
  catch { return []; }
}

export const useInventory = defineStore("inventory", () => {
  const client = useQueryClient();
  const token = ref(sessionStorage.getItem("stuffmap-lan:token") ?? "");
  const enabled = computed(() => !!token.value);
  const device = localStorage.getItem("stuffmap-lan:device") ?? `web-${id()}`;
  localStorage.setItem("stuffmap-lan:device",device);
  const saved = ref<Blocked[]>(storedConflicts());
  const notice = ref("");
  let noticeTimer: ReturnType<typeof setTimeout> | undefined;
  function flash(message: string) {
    notice.value = message;
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => { notice.value = ""; }, 3000);
  }
  const queryKey = computed(() => ["inventory", token.value]);
  const query = useQuery({ queryKey, queryFn: () => readSnapshot(token.value), refetchInterval: 4000, enabled, retry: false });
  const snapshot = computed(() => query.data.value);
  const conflicts = computed(() => saved.value.filter(c => c.database.database_id === snapshot.value?.database_id));
  const refresh = () => client.invalidateQueries({queryKey: queryKey.value});

  async function connect(newToken: string) {
    const data = await readSnapshot(newToken.trim());
    client.setQueryData(["inventory",newToken.trim()],data);
    sessionStorage.setItem("stuffmap-lan:token",newToken.trim());
    token.value = newToken.trim();
  }
  function disconnect() {
    const key = queryKey.value;
    token.value = "";
    sessionStorage.removeItem("stuffmap-lan:token");
    client.removeQueries({ queryKey: key, exact: true });
  }
  function save(values: Blocked[]) {
    localStorage.setItem(BLOCKED, JSON.stringify(values));
    saved.value = values;
  }
  const mutation = useMutation({mutationFn: async ({ changes, atomic, basis }: { changes: Mutation[]; atomic: boolean; basis: Snapshot }) => {
    const result = await postChanges(token.value,basis,device,changes,atomic);
    if (result.conflicts.length) {
      const blocked = atomic ? changes : changes.filter(c => result.conflicts.some(x => x.operation_id===c.operation_id));
      save([...storedConflicts(), {
        key:id(), database:{database_id:basis.database_id,generation:basis.generation}, changes:blocked, conflicts:result.conflicts, atomic,
      }]);
    }
    await refresh();
    return result;
  }, onError: () => refresh() });

  function current() {
    if (!snapshot.value) throw new Error("No inventory snapshot");
    return snapshot.value;
  }
  async function push(changes: Mutation[], atomic = false, basis = current()) {
    if (!changes.length) return { applied:0, skipped:0, accepted:{}, conflicts:[] };
    return mutation.mutateAsync({changes,atomic,basis});
  }
  async function resolve(blocked: Blocked, mine: boolean) {
    if (mine) {
      if (blocked.database.generation !== current().generation) throw new Error("The database was restored. Review the current inventory before reapplying an older edit.");
      await push(blocked.changes.map(change => ({ ...change, operation_id:id(), base_revision:blocked.conflicts.find(c => c.operation_id===change.operation_id)?.actual_revision ?? change.base_revision })), blocked.atomic);
    }
    save(storedConflicts().filter(c => c.key!==blocked.key));
    await refresh();
  }
  async function upload(file: File, basis = current()): Promise<{id:string}> {
    const form = new FormData();
    form.append("file",file,file.name);
    return (await api("/photos",token.value,form,basis)).json();
  }
  async function loadPhoto(blob: string) {
    return (await api(`/photos/${encodeURIComponent(blob)}`,token.value,undefined,current())).blob();
  }
  return { token, snapshot, conflicts, notice, flash, loading:query.isFetching, error:query.error, writing:mutation.isPending, connect, disconnect, refresh, push, resolve, upload, loadPhoto };
});
