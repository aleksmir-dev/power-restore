## Power On After Power Loss 1.1.0

Утилита для **Windows Server 2016** (и Windows 10 x64): включает параметр BIOS/UEFI, при котором сервер автоматически включается после пропадания электроэнергии (AC Power Loss / Restore on AC Power Loss).

### Установка

| Файл | Что это |
|---|---|
| **PowerRestore-Setup-1.1.0.exe** | Установщик (ярлык в «Пуск», штатное удаление) |
| **PowerRestore-portable-1.1.0.zip** | Портативная: распаковать → `power-restore.exe` |

Python не нужен.

### Что делает

1. Определяет производителя и модель сервера (Dell PowerEdge, HPE ProLiant, Lenovo ThinkSystem, Supermicro, прочие).
2. Читает текущее значение параметра «включать после потери питания» через WMI-провайдер производителя:
   - **Dell** — `root\dcim\sysman` (iDRAC): `DCIM_BIOSEnumeration` → `Restore on AC Power Loss`
   - **HPE** — `root\hp\InstrumentedBIOS`: `HP_BIOSSetting` → `Power-On Delay` / `AC Input Power`
   - **Lenovo** — `root\wmi`: `Lenovo_BiosSetting` → `After Power Loss`
   - **прочие** — `ipmitool` / BIOS Setup
3. Показывает большой статус: 🟢 **Включено** / 🔴 **Выключено** / ⚠ **Не удалось прочитать**.
4. Кнопка **«✓ Включить»** (нужны права администратора) — применяет настройку через `SetBIOSAttributes` / `SetBiosSetting` / `HP_BIOSSettingInterface`, либо подсказывает, что сделать.
5. Если автоматически нельзя (нет провайдера / нет прав / обычный ПК) — **точные рекомендации**: пункт меню BIOS, iDRAC/iLO путь, команда `ipmitool chassis policy set always-on`.

### Требования

- Windows Server 2016 / Windows 10 x64
- Для изменения — права администратора
- Файлы не подписаны: SmartScreen покажет «неизвестный издатель»

### Ограничения

- Изменение CMOS/BIOS-настроек возможно только через провайдера производителя (Dell iDRAC, HPE iLO, Lenovo XCC) или IPMI/Redfish. На обычных ПК/ноутбуках параметр задаётся только в BIOS Setup (F2/Del при загрузке) — утилита покажет соответствующие рекомендации.
- Без соответствующего WMI-провайдера (или без прав) «Включить» не сработает — будет ряд точных инструкций по BIOS/утилитам.
