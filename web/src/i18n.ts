import { ref } from "vue";

const en = {
  inventory:"Inventory", locations:"Locations", zones:"Zones", containers:"Containers", items:"Items", photos:"Photos", regions:"Polygons",
  tags:"Tags", custom_fields:"Custom fields", item_tags:"Item tags", item_custom_fields:"Values", item_relations:"Item links",
  connect:"Connect", token:"Access token", disconnected:"Enter the token from your sync server’s .env.", disconnect:"Disconnect", refresh:"Refresh", loading:"Loading…",
  offline:"Server unavailable. The last loaded inventory is still displayed.", favorites:"Favorites", search:"Search", searchLabel:"Search name, notes, barcode, tags or values", trash:"Trash",
  backups:"Backups", conflicts:"Conflicts", language:"Language", theme:"Theme", dark:"Dark", light:"Light", system:"System", rev:"Revision",
  add:"Add", edit:"Edit", save:"Save", cancel:"Cancel", delete:"Delete", restore:"Restore", selected:"Selected", options:"Options", empty:"Nothing here yet.",
  name:"Name", description:"Description", sort_order:"Order", location_id:"Location", zone_id:"Zone", parent_container_id:"Parent container", container_id:"Container",
  color:"Color", icon:"Icon", is_favorite:"Favorite", additional_info:"Additional information", quantity:"Quantity", placement_note:"Placement note", barcode:"Barcode",
  expiry_date:"Date", expiry_type:"Date type", warranty:"Warranty", expiration:"Expiration", notify_days_before:"Remind (days before)", move:"Move",
  newLocation:"New location", createHint:"Choose a record from the tree to edit it.", changed:"The server changed this record. Your form was not overwritten.", unsaved:"You have unsaved edits. Leave this form?",
  missing:"This record does not exist in the current database.", deleteConfirm:"Delete these records and their descendants?", restoreConfirm:"Restore the selected groups?",
  photoUpload:"Upload photo", photoReplace:"Replace image", photoDelete:"Delete photo", photoSaveOrder:"Save photo order", photoAlt:"Inventory photo", file:"File", noPhoto:"Photo unavailable",
  polygon:"Polygon", addPolygon:"New polygon", editPolygon:"Edit polygon", draw:"Click the image to add points; drag a point to move it.", undoPoint:"Undo point", clearPoints:"Clear points", target:"Label as", noTargets:"Create a zone or container to label the photo.",
  links:"Tags, values and links", addTag:"Add tag", addValue:"Add value", addLink:"Add link", value:"Value", role_a:"Role here", role_b:"Role there", relatedItem:"Related item",
  mine:"My version", server:"Server version", useMine:"Use mine", useServer:"Use server", conflictHint:"Both versions are saved here. Choose one before retrying.",
  exportZip:"Download full ZIP", importZip:"Restore ZIP", importConfirm:"Replace server inventory with this archive? A rollback archive will be saved.", rollback:"Rollback copy", noBackup:"No backups yet.",
  defaultContainer:"Items directly in zone", serverRestored:"Database restored; reconnect other devices.", viewArchive:"ZIP archive", stopEditing:"Close editor",
};
const ru: Record<keyof typeof en,string> = {
  inventory:"Инвентарь", locations:"Места", zones:"Зоны", containers:"Контейнеры", items:"Вещи", photos:"Фото", regions:"Полигоны",
  tags:"Метки", custom_fields:"Пользовательские поля", item_tags:"Метки вещей", item_custom_fields:"Значения", item_relations:"Связи вещей",
  connect:"Подключиться", token:"Токен доступа", disconnected:"Введите токен из .env сервера синхронизации.", disconnect:"Отключиться", refresh:"Обновить", loading:"Загрузка…",
  offline:"Сервер недоступен. Показаны последние полученные данные.", favorites:"Избранное", search:"Поиск", searchLabel:"Поиск по названию, заметке, штрихкоду, меткам или значениям", trash:"Корзина",
  backups:"Резервные копии", conflicts:"Конфликты", language:"Язык", theme:"Тема", dark:"Тёмная", light:"Светлая", system:"Системная", rev:"Ревизия",
  add:"Добавить", edit:"Редактировать", save:"Сохранить", cancel:"Отмена", delete:"Удалить", restore:"Восстановить", selected:"Выбрано", options:"Действия", empty:"Пока ничего нет.",
  name:"Название", description:"Описание", sort_order:"Порядок", location_id:"Место", zone_id:"Зона", parent_container_id:"Родительский контейнер", container_id:"Контейнер",
  color:"Цвет", icon:"Значок", is_favorite:"Избранное", additional_info:"Дополнительная информация", quantity:"Количество", placement_note:"Заметка о размещении", barcode:"Штрихкод",
  expiry_date:"Дата", expiry_type:"Тип срока", warranty:"Гарантия", expiration:"Годность", notify_days_before:"Напомнить за (дней)", move:"Переместить",
  newLocation:"Новое место", createHint:"Выберите запись в дереве, чтобы открыть редактор.", changed:"Запись изменилась на сервере. Ваша форма не перезаписана.", unsaved:"Есть несохранённые изменения. Закрыть форму?",
  missing:"Записи нет в текущей базе.", deleteConfirm:"Удалить выбранные записи и их потомков?", restoreConfirm:"Восстановить выбранные группы?",
  photoUpload:"Загрузить фото", photoReplace:"Заменить изображение", photoDelete:"Удалить фото", photoSaveOrder:"Сохранить порядок фото", photoAlt:"Фотография объекта", file:"Файл", noPhoto:"Фото недоступно",
  polygon:"Полигон", addPolygon:"Новый полигон", editPolygon:"Изменить полигон", draw:"Нажмите на фото, чтобы добавить точки. Точки можно перетащить.", undoPoint:"Убрать точку", clearPoints:"Очистить", target:"Отметить на фото", noTargets:"Создайте зону или контейнер, чтобы разметить фото.",
  links:"Метки, поля и связи", addTag:"Добавить метку", addValue:"Добавить значение", addLink:"Добавить связь", value:"Значение", role_a:"Роль здесь", role_b:"Роль там", relatedItem:"Связанная вещь",
  mine:"Моя версия", server:"Версия сервера", useMine:"Оставить мою", useServer:"Принять серверную", conflictHint:"Обе версии сохранены. Выберите одну из них.",
  exportZip:"Скачать полный ZIP", importZip:"Восстановить ZIP", importConfirm:"Заменить данные сервера содержимым архива? Текущая копия сохранится для отката.", rollback:"Копия для отката", noBackup:"Копий пока нет.",
  defaultContainer:"Вещи непосредственно в зоне", serverRestored:"База восстановлена; переподключите другие устройства.", viewArchive:"ZIP-архив", stopEditing:"Закрыть редактор",
};
export type Label = keyof typeof en;
export const language = ref<"ru"|"en">((localStorage.getItem("stuffmap-lan:language") ?? navigator.language).startsWith("ru") ? "ru" : "en");
export function t(key: Label) { return (language.value === "ru" ? ru : en)[key]; }
