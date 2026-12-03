export const inventory = ["locations", "zones", "containers", "items"] as const;
export const tableNames = [...inventory, "photos", "regions", "tags", "custom_fields", "item_tags", "item_custom_fields", "item_relations"] as const;
export type Table = typeof tableNames[number];
export type Entity = typeof inventory[number];
export type Data = Record<string, string | number | null>;
export type Row = Data & { rev: number; deleted_at: number | null };
export type Tables = Record<Table, Row[]>;
export type Snapshot = { tables: Tables; rev: number; database_id: string; generation: string; protocol_version: number; service_version: string };
export type Mutation = { table: Table; op: "upsert" | "delete"; data: Data; base_revision: number; operation_id?: string };
export type Conflict = { table: Table; operation_id: string; data: Data; deleted: boolean; actual_revision: number; expected_revision: number; row_key: string };
export const kinds = { locations: "location", zones: "zone", containers: "container", items: "item" } as const;

const composite = { item_tags: ["item_id", "tag_id"], item_custom_fields: ["item_id", "custom_field_id"], item_relations: ["item_a_id", "item_b_id"] } as const;
export function primaryKey(table: Table, row: Data): Data {
  return Object.fromEntries((table in composite ? composite[table as keyof typeof composite] : ["id"]).map(k => [k, row[k]]));
}
export function rowKey(table: Table, row: Data) {
  return Object.values(primaryKey(table, row)).join("|");
}
export function id() {
  // getRandomValues is also available on http://LAN-IP in browsers.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const h = Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0,8)}-${h.slice(8,12)}-${h.slice(12,16)}-${h.slice(16,20)}-${h.slice(20)}`;
}
export const epoch = () => Math.floor(Date.now() / 1000);
export const live = (rows: Row[]) => rows.filter(row => !row.deleted_at);
export const entryOrder = (a: Row, b: Row) => Number(a.sort_order ?? 0) - Number(b.sort_order ?? 0) || String(a.name ?? a.id).localeCompare(String(b.name ?? b.id));

export function upsert(table: Table, data: Data, row?: Row): Mutation {
  return { table, data, base_revision: row?.rev ?? 0, op: "upsert", operation_id: id() };
}
export function remove(table: Table, row: Row, batch?: string): Mutation {
  return { table, data: { ...primaryKey(table, row), ...(batch ? { delete_batch_id: batch } : {}) }, base_revision: row.rev, op: "delete", operation_id: id() };
}
export function clean(row: Row): Data {
  const { rev, deleted_at, ...data } = row;
  return data;
}

export type Node = { table: Entity; row: Row; children: Node[] };
export function inventoryTree(tables: Tables): Node[] {
  const index = new Map<string, Node>();
  for (const table of inventory) {
    for (const row of live(tables[table]).sort(entryOrder)) index.set(`${table}/${row.id}`, { table, row, children: [] });
  }
  const roots: Node[] = [];
  for (const node of index.values()) {
    const { table, row } = node;
    const parent = table === "zones" ? `locations/${row.location_id}` : table === "containers" ?
      row.parent_container_id ? `containers/${row.parent_container_id}` : `zones/${row.zone_id}` : table === "items" ?
      row.container_id ? `containers/${row.container_id}` : `locations/${row.location_id}` : "";
    if (!parent) roots.push(node);
    else index.get(parent)?.children.push(node);
  }
  return roots;
}
export function subcontainers(tables: Tables, root: Data): Row[] {
  const seen = new Set([root.id]);
  const result: Row[] = [];
  const stack = [root.id];
  const children = new Map<Data[string],Row[]>();
  for (const row of live(tables.containers)) {
    const group = children.get(row.parent_container_id) ?? [];
    group.push(row);
    children.set(row.parent_container_id, group);
  }
  while (stack.length) for (const row of children.get(stack.pop()!) ?? []) {
    if (!seen.has(row.id)) { seen.add(row.id); result.push(row); stack.push(row.id); }
  }
  return result;
}

export function deletionGroup(tables: Tables, selection: {table:Table;row:Row}[]): Mutation[] {
  const selected = new Map<Table, Set<Data[string]>>();
  const mutations = new Map<string, Mutation>();
  const batch = id();
  function add(table: Table, row: Row, soft = false) {
    if (row.deleted_at) return;
    const keys = selected.get(table) ?? new Set();
    keys.add(row.id);
    selected.set(table, keys);
    mutations.set(`${table}/${rowKey(table,row)}`, remove(table, row, soft ? batch : undefined));
  }
  for (const {table,row} of selection) add(table,row,inventory.includes(table as Entity));
  const has = (table: Table, key: Data[string]) => selected.get(table)?.has(key);
  for (const row of live(tables.zones)) if (has("locations",row.location_id)) add("zones",row,true);
  for (const row of live(tables.containers)) if (has("zones",row.zone_id)) add("containers",row,true);
  for (const row of live(tables.containers)) if (has("containers",row.id)) for (const child of subcontainers(tables,row)) add("containers",child,true);
  for (const row of live(tables.items)) if (has("containers",row.container_id) || has("locations",row.location_id)) add("items",row,true);
  for (const row of live(tables.regions)) if (has("photos",row.photo_id)) add("regions",row);
  for (const row of live(tables.item_tags)) if (has("tags",row.tag_id)) add("item_tags",row);
  for (const row of live(tables.item_custom_fields)) if (has("custom_fields",row.custom_field_id)) add("item_custom_fields",row);
  return [...mutations.values()].sort((a,b) => tableNames.indexOf(b.table)-tableNames.indexOf(a.table));
}
