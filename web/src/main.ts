import { createApp } from "vue";
import { createPinia } from "pinia";
import { VueQueryPlugin } from "@tanstack/vue-query";
import { createRouter, createWebHashHistory } from "vue-router";
import App from "./App.vue";
import InventoryView from "./InventoryView.vue";
import RecordsView from "./RecordsView.vue";
import AdminView from "./AdminView.vue";
import "./style.css";

const router = createRouter({ history:createWebHashHistory(), routes:[
  {path:"/", redirect:"/inventory"},
  {path:"/inventory", component:InventoryView},
  {path:"/inventory/:table/:id", component:InventoryView},
  {path:"/inventory/:table", component:InventoryView},
  {path:"/records/:section(search|favorites|trash|tags|custom_fields)", component:RecordsView},
  {path:"/admin/:section(backups|conflicts)", component:AdminView},
  {path:"/:pathMatch(.*)*", redirect:"/inventory"},
] });
createApp(App).use(createPinia()).use(VueQueryPlugin).use(router).mount("#app");
